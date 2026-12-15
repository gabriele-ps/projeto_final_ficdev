"""Retenção de dados pessoais (RNF-LGPD-06, #49).

Os prazos ficam em ``config/dominio/retencao.json``. O job diário ``retencao_lgpd`` (Núcleo)
chama :func:`aplicar_retencao` **antes** de ``gold.carregar()``, para que a conversa apagada
saia também do painel no mesmo dia.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal, get_args

import psycopg
from pydantic import BaseModel, ConfigDict, Field, model_validator

log = logging.getLogger(__name__)

DIAS_OTP_FICTICIO = 1
"""Dias depois de expirar em que o desafio fictício (#143) é apagado (#151). Fora do retencao.json:
o fictício não tem destinatário nem dado pessoal, então o prazo não é configurável."""

ARQUIVO_REGRAS = Path(__file__).resolve().parents[3] / "config" / "dominio" / "retencao.json"

Categoria = Literal["conversas", "otp", "logs_tecnicos", "auditoria"]


class RegraRetencao(BaseModel):
    """Uma regra de retenção, com os campos de ``RegraRetencao`` em ``contracts/openapi.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    categoria: Categoria
    prazo_dias: int = Field(ge=30, le=3650, strict=True)
    acao: Literal["excluir"]
    base: str = Field(min_length=10)


class _ArquivoRetencao(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"]
    regras: list[RegraRetencao]

    @model_validator(mode="after")
    def _uma_regra_por_categoria(self) -> _ArquivoRetencao:
        if sorted(r.categoria for r in self.regras) != sorted(get_args(Categoria)):
            raise ValueError("cada categoria deve aparecer exatamente uma vez")
        return self


class ResultadoRetencao(BaseModel):
    """O que foi feito numa categoria. ``contagens`` traz linhas por tabela, nunca conteúdo."""

    categoria: Categoria
    status: Literal["ok", "erro"]
    contagens: dict[str, int] = Field(default_factory=dict)
    erro: str | None = None
    """Só o nome da classe do erro."""


def carregar_regras(caminho: Path = ARQUIVO_REGRAS) -> list[RegraRetencao]:
    """Lê e valida o arquivo de regras. Arquivo inválido levanta erro: nada é apagado com prazo duvidoso."""
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return _ArquivoRetencao.model_validate(dados).regras


def apagar_arquivos_sem_uso(conn: psycopg.Connection[Any], ids: Sequence[Any] | None = None) -> int:
    """Apaga de ``bronze.arquivo`` os originais de anexos que nada mais referencia.

    Com ``ids``, só esses. Sem ``ids``, todos os gravados há mais de um dia, o que inclui os que
    sobraram de anexos excluídos pelo usuário. Se alguém reutilizar um arquivo durante a limpeza,
    nenhum é apagado e a próxima execução tenta de novo.
    """
    try:
        with conn.transaction():
            return conn.execute(
                "DELETE FROM bronze.arquivo b WHERE b.origem_dado = 'anexo'"
                " AND CASE WHEN %(ids)s::uuid[] IS NULL THEN b.data_ingestao < now() - interval '1 day'"
                " ELSE b.id = ANY(%(ids)s::uuid[]) END"
                " AND NOT EXISTS (SELECT 1 FROM app.anexo a WHERE a.arquivo_id = b.id)"
                " AND NOT EXISTS (SELECT 1 FROM silver.documento_versao v WHERE v.arquivo_id = b.id)",
                {"ids": None if ids is None else list(ids)},
            ).rowcount
    except psycopg.errors.ForeignKeyViolation:
        # Se este aviso se repetir todo dia, há outra tabela usando bronze.arquivo: inclua-a na consulta.
        log.warning("arquivo_reutilizado_durante_a_limpeza")
        return 0


# A conversa vence pela última mensagem. atualizado_em não serve: renomear a conversa o altera.
_CONVERSAS_VENCIDAS = (
    "SELECT c.id FROM app.conversa c WHERE greatest(c.criado_em,"
    " (SELECT max(m.criado_em) FROM app.mensagem m WHERE m.conversa_id = c.id))"
    " < now() - make_interval(days => %(dias)s)"
)


def _conversas(conn: psycopg.Connection[Any], dias: int) -> dict[str, int]:
    travadas = conn.execute(_CONVERSAS_VENCIDAS + " FOR UPDATE SKIP LOCKED", {"dias": dias}).fetchall()
    # Confere de novo com a trava: uma mensagem pode ter chegado entre a busca e a trava.
    vencidas = conn.execute(
        _CONVERSAS_VENCIDAS + " AND c.id = ANY(%(ids)s)", {"dias": dias, "ids": [t[0] for t in travadas]}
    ).fetchall()
    ids = [v[0] for v in vencidas]
    # O anexo que foi para uma solicitação segue o prazo dela.
    anexos = conn.execute(
        "DELETE FROM app.anexo a WHERE a.solicitacao_id IS NULL AND ("
        " a.mensagem_id IN (SELECT m.id FROM app.mensagem m WHERE m.conversa_id = ANY(%(ids)s))"
        " OR (a.mensagem_id IS NULL AND a.criado_em < now() - make_interval(days => %(dias)s)))",
        {"ids": ids, "dias": dias},
    ).rowcount
    conversas = conn.execute("DELETE FROM app.conversa WHERE id = ANY(%s)", (ids,)).rowcount
    return {"conversa": conversas, "anexo": anexos, "arquivo": apagar_arquivos_sem_uso(conn)}


def _otp(conn: psycopg.Connection[Any], dias: int) -> dict[str, int]:
    # O código vale 10 minutos, então o que passou do prazo (mínimo de 30 dias) já expirou.
    # O desafio fictício (#143) não tem destinatário nem uso: sai 1 dia depois de expirar (#151).
    # O convite é uma credencial de uso único enviada por e-mail, como o código: segue o mesmo prazo.
    contagens = {
        "otp": conn.execute(
            "DELETE FROM app.otp WHERE criado_em < now() - make_interval(days => %s)"
            " OR (ficticio AND expira_em < now() - make_interval(days => %s))",
            (dias, DIAS_OTP_FICTICIO),
        ).rowcount,
        "convite": conn.execute(
            "DELETE FROM app.convite WHERE expira_em < now() - make_interval(days => %s)", (dias,)
        ).rowcount,
    }
    contagens["convite_expirado"] = conn.execute(
        "UPDATE app.convite SET situacao = 'expirado' WHERE situacao = 'pendente' AND expira_em <= now()"
    ).rowcount
    return contagens


def _logs_tecnicos(conn: psycopg.Connection[Any], dias: int) -> dict[str, int]:
    comandos = {
        "refresh_token": "DELETE FROM app.refresh_token WHERE expira_em < now() - make_interval(days => %s)",
        # Sessão com refresh token recente ainda pode estar em uso, mesmo que o login seja antigo.
        "sessao": "DELETE FROM app.sessao s"
        " WHERE coalesce(s.revogado_em, s.criado_em) < now() - make_interval(days => %s)"
        " AND NOT EXISTS (SELECT 1 FROM app.refresh_token t WHERE t.sessao_id = s.id"
        " AND s.revogado_em IS NULL)",
        "limite_requisicao": "DELETE FROM app.limite_requisicao"
        " WHERE janela_inicio < now() - make_interval(days => %s)",
        "idempotencia": "DELETE FROM app.idempotencia WHERE criado_em < now() - make_interval(days => %s)",
        # A linha fica: ferramenta, resultado, duração e custo alimentam a auditoria e o painel.
        "chamada_ferramenta": "UPDATE audit.chamada_ferramenta SET entrada = NULL, saida = NULL"
        " WHERE num_nonnulls(entrada, saida) > 0 AND criado_em < now() - make_interval(days => %s)",
        "execucao_agente": "UPDATE audit.execucao_agente SET erro = NULL"
        " WHERE erro IS NOT NULL AND iniciado_em < now() - make_interval(days => %s)",
        # O relato fica. Sai o código, que pode levar à conta pela auditoria (guardada por 5 anos).
        "relato_acessibilidade": "UPDATE app.relato_acessibilidade SET codigo_suporte = NULL"
        " WHERE codigo_suporte IS NOT NULL AND recebido_em < now() - make_interval(days => %s)",
    }
    return {tabela: conn.execute(comando, (dias,)).rowcount for tabela, comando in comandos.items()}


def _auditoria(conn: psycopg.Connection[Any], dias: int) -> dict[str, int]:
    """Só conta: apagar quebraria a cadeia de hash (RNF-SEG-12). Ver docs/dados/modelo-operacional.md."""
    linha = conn.execute(
        "SELECT count(*) FROM audit.evento WHERE ocorrido_em < now() - make_interval(days => %s)", (dias,)
    ).fetchone()
    return {"evento_vencido_nao_apagado": linha[0] if linha else 0}


_ROTINAS: dict[str, Callable[[psycopg.Connection[Any], int], dict[str, int]]] = {
    "conversas": _conversas,
    "otp": _otp,
    "logs_tecnicos": _logs_tecnicos,
    "auditoria": _auditoria,
}


def aplicar_retencao(
    conn: psycopg.Connection[Any], regras: Sequence[RegraRetencao] | None = None
) -> list[ResultadoRetencao]:
    """Apaga o que passou do prazo. Pode ser repetida sem efeito extra.

    Entrada: conexão com o papel ``seplag_app``, em ``READ COMMITTED`` e sem transação aberta, e as
    regras (por padrão, as do arquivo). Saída: um resultado por regra. Cada categoria tem a própria
    transação: o erro de uma não desfaz nem impede as outras.
    """
    resultados = []
    for regra in carregar_regras() if regras is None else regras:
        try:
            with conn.transaction():
                contagens = _ROTINAS[regra.categoria](conn, regra.prazo_dias)
            resultado = ResultadoRetencao(categoria=regra.categoria, status="ok", contagens=contagens)
        except psycopg.Error as erro:
            # A mensagem do banco pode trazer valores da linha: fica só o nome da classe.
            resultado = ResultadoRetencao(categoria=regra.categoria, status="erro", erro=type(erro).__name__)
        log.log(
            logging.INFO if resultado.status == "ok" else logging.ERROR,
            "retencao",
            extra={"dados": resultado.model_dump()},
        )
        resultados.append(resultado)
    return resultados
