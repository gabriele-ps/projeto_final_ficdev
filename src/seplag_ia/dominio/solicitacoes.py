"""Solicitações do próprio usuário: criação com protocolo, idempotência, anexos e consulta (#28).

Regras (RF01, RF02, RF19, RN01, RN02, RN03, ADR-006, ADR-007):

* **Protocolo** ``SEPLAG-AAAA-NNNNNN``: sequência por ano, gerada pelo repositório na mesma
  operação atômica que grava a solicitação (no Postgres, ``app.proximo_protocolo`` do PR #86). O
  ano é o da data de criação em America/Cuiaba.
* **Idempotência** por ``(usuario_id, operacao, Idempotency-Key)``: mesma chave e mesmo corpo
  devolvem a solicitação já criada (``repetida = True``); mesma chave e corpo diferente →
  ``Conflito`` (409). A conferência final acontece dentro da operação atômica do repositório,
  então requisições simultâneas com a mesma chave criam uma solicitação só.
* **Reabertura** (RN03): ``protocolo_origem`` precisa ser do próprio usuário e estar em
  ``cancelada_por_decurso``; senão 422 com a mesma mensagem (não revela se o protocolo existe).
* **Posse**: o ``usuario_id`` vem sempre do token. Protocolo ou anexo de outro usuário → 404.
* **Situação pública**: toda saída para o solicitante passa por
  :mod:`seplag_ia.dominio.situacao_publica` (nunca o estado interno).
* **Pendências públicas** (ADR-007): só as do último pedido de complementação feito por uma
  pessoa da equipe, só em ``aguardando_complementacao`` e nunca ``FUNDAMENTACAO_INSUFICIENTE``.
  O prazo é calculado aqui (data em que a solicitação entrou em ``aguardando_complementacao`` +
  prazo de complementação do serviço no catálogo), com a fonte ou a marca de simulação.
* **Complementação** (``solicitacoes_complementar``, #114): só o dono, só em
  ``aguardando_complementacao``; leva a ``em_processamento`` pela
  :class:`~seplag_ia.dominio.maquina_estados.MaquinaEstados` (histórico e auditoria na mesma
  transação). Texto e campos cifrados; anexos validados como na criação; idempotente pela chave.
  Fora da situação → 409 com a situação **pública** (``conflito_para_solicitante``, ADR-006).
* **Texto livre cifrado**: descrição e campos do serviço vão ao repositório só como ``bytes``
  de um :class:`~seplag_ia.core.seguranca.cifragem.Cifrador`. Nenhum log leva texto livre,
  CPF ou nome de arquivo.

Organização: modelos em :mod:`~seplag_ia.dominio.solicitacoes_modelos`, portas (``Protocol``)
em :mod:`~seplag_ia.dominio.solicitacoes_portas`, implementação em memória em
:mod:`~seplag_ia.dominio.solicitacoes_memoria` e, aqui, o serviço e a projeção pública. Este
módulo reexporta modelos e portas.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime
from types import MappingProxyType
from uuid import UUID, uuid4

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.anexos import validar_arquivo
from seplag_ia.dominio.catalogo import Catalogo, PrazoComplementacao
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.repositorios import Solicitacao, UnidadeDeTrabalho
from seplag_ia.dominio.situacao_publica import (
    EventoPublico,
    SituacaoPublica,
    conflito_para_solicitante,
    estados_internos_de,
    linha_do_tempo_publica,
    situacao_publica,
)
from seplag_ia.dominio.solicitacoes_modelos import (
    CODIGOS_INTERNOS,
    DESCRICAO_MINIMA_CARACTERES,
    FORMATO_PROTOCOLO,
    MAX_CAMPOS,
    MAX_CHAVE_CAMPO,
    MAX_SEQUENCIA_ANO,
    MAX_TEXTO_CAMPO,
    MSG_ANEXO_NAO_ENCONTRADO,
    MSG_ANEXO_VINCULADO,
    MSG_ANEXOS,
    MSG_CAMPOS_DEMAIS,
    MSG_CHAVE_REUSADA,
    MSG_DESCRICAO_CURTA,
    MSG_NAO_ENCONTRADA,
    MSG_PROTOCOLO_ORIGEM,
    MSG_SERVICO,
    OPERACAO_COMPLEMENTAR,
    OPERACAO_CRIAR,
    ChaveIdempotencia,
    CodigoPendencia,
    ComplementacaoNova,
    CriacaoSolicitacao,
    DetalhePublico,
    EntradaComplementacao,
    EntradaSolicitacao,
    NovaSolicitacao,
    PaginaResumos,
    PedidoComplementacaoRegistrado,
    PendenciaPublica,
    PendenciaRegistrada,
    RegistroAnexo,
    RegistroIdempotencia,
    RegistroSolicitacao,
    RespostaPublica,
    RespostaPublicadaRegistro,
    ResultadoComplementacao,
    ResultadoCriacao,
    ResumoPublico,
    SolicitacaoCompleta,
    ValorCampo,
    formatar_protocolo,
)
from seplag_ia.dominio.solicitacoes_portas import (
    AnexoIndisponivel,
    RepositorioAnexos,
    RepositorioComplementacao,
    RepositorioSolicitacoes,
    UnidadeDeTrabalhoComplementacao,
)

# Reexporta modelos e portas: quem importava de ``dominio.solicitacoes`` continua funcionando.
__all__ = [
    "CODIGOS_INTERNOS",
    "DESCRICAO_MINIMA_CARACTERES",
    "FORMATO_PROTOCOLO",
    "MAX_CAMPOS",
    "MAX_CHAVE_CAMPO",
    "MAX_SEQUENCIA_ANO",
    "MAX_TEXTO_CAMPO",
    "MSG_ANEXOS",
    "MSG_ANEXO_NAO_ENCONTRADO",
    "MSG_ANEXO_VINCULADO",
    "MSG_CAMPOS_DEMAIS",
    "MSG_CHAVE_REUSADA",
    "MSG_DESCRICAO_CURTA",
    "MSG_NAO_ENCONTRADA",
    "MSG_PROTOCOLO_ORIGEM",
    "MSG_SERVICO",
    "OPERACAO_COMPLEMENTAR",
    "OPERACAO_CRIAR",
    "AnexoIndisponivel",
    "ChaveIdempotencia",
    "CodigoPendencia",
    "ComplementacaoNova",
    "CriacaoSolicitacao",
    "DetalhePublico",
    "EntradaComplementacao",
    "EntradaSolicitacao",
    "NovaSolicitacao",
    "PaginaResumos",
    "PedidoComplementacaoRegistrado",
    "PendenciaPublica",
    "PendenciaRegistrada",
    "RegistroAnexo",
    "RegistroIdempotencia",
    "RegistroSolicitacao",
    "RepositorioAnexos",
    "RepositorioComplementacao",
    "RepositorioSolicitacoes",
    "RespostaPublica",
    "RespostaPublicadaRegistro",
    "ResultadoComplementacao",
    "ResultadoCriacao",
    "ResumoPublico",
    "ServicoSolicitacoes",
    "SolicitacaoCompleta",
    "UnidadeDeTrabalhoComplementacao",
    "ValorCampo",
    "formatar_protocolo",
]

log = logging.getLogger("seplag_ia.dominio.solicitacoes")


# --------------------------------------------------------------------------- serviço
def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _como_uuid(valor: str | UUID) -> UUID | None:
    if isinstance(valor, UUID):
        return valor
    try:
        return UUID(valor)
    except (ValueError, TypeError, AttributeError):
        return None


class ServicoSolicitacoes:
    """Casos de uso do solicitante sobre as próprias solicitações e anexos.

    Args:
        repositorio: persistência das solicitações.
        anexos: persistência dos anexos (precisa enxergar os mesmos dados de ``repositorio``,
            porque a criação vincula os anexos na mesma operação).
        catalogo: catálogo de serviços (só leitura).
        cifrador: cifra a descrição e os campos antes de gravar.
        relogio: fonte de data e hora com fuso (injetável nos testes).
    """

    def __init__(
        self,
        repositorio: RepositorioSolicitacoes,
        anexos: RepositorioAnexos,
        catalogo: Catalogo,
        cifrador: Cifrador,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self.repositorio = repositorio
        self.anexos = anexos
        self.catalogo = catalogo
        self.cifrador = cifrador
        self._relogio = relogio

    # ---------------------------------------------------------------- criação
    def criar(
        self, usuario_id: UUID, entrada: EntradaSolicitacao, chave_idempotencia: str
    ) -> CriacaoSolicitacao:
        """Abre a solicitação (``solicitacoes_criar``) e gera o protocolo.

        Entrada: dono (do token), corpo validado e o cabeçalho ``Idempotency-Key``.
        Saída: :class:`CriacaoSolicitacao` (``repetida=True`` quando a chave já tinha sido usada
        com o mesmo corpo; a API responde 200 em vez de 201).

        Reabertura (RN03): o mesmo ``protocolo_origem`` pode ser reaberto mais de uma vez
        (decisão da líder técnica, 13/12/2026); o clique duplo já é coberto pela idempotência.

        Erros: ``Conflito`` (409, chave com outro corpo); ``DadosInvalidos`` (422: serviço que
        não aceita solicitação formal, ``protocolo_origem`` inválido, anexo indisponível).
        """
        chave = ChaveIdempotencia(usuario_id, OPERACAO_CRIAR, chave_idempotencia, entrada.hash_corpo())
        anterior = self.repositorio.buscar_idempotencia(usuario_id, OPERACAO_CRIAR, chave_idempotencia)
        if anterior is not None:
            if anterior.corpo_hash != chave.corpo_hash:
                raise Conflito(MSG_CHAVE_REUSADA)
            registro = self.repositorio.obter(anterior.recurso_id)
            if registro is None:  # pragma: no cover - chave sem recurso é erro de persistência
                raise RuntimeError("chave de idempotência sem solicitação")
            return CriacaoSolicitacao(self._detalhe(self._completa(registro)), repetida=True)

        self._validar_criacao(usuario_id, entrada)
        nova = NovaSolicitacao(
            id=uuid4(),
            usuario_id=usuario_id,
            servico=entrada.servico,
            descricao_cifrada=self.cifrador.cifrar(entrada.descricao),
            campos_cifrados=(
                self.cifrador.cifrar(json.dumps(dict(entrada.campos), ensure_ascii=False, sort_keys=True))
                if entrada.campos
                else None
            ),
            anexo_ids=entrada.anexo_ids,
            conversa_id=entrada.conversa_id,
            protocolo_origem=entrada.protocolo_origem,
            criada_em=self._agora(),
            correlation_id=correlation_id_atual.get(),
        )
        try:
            resultado = self.repositorio.criar(nova, chave)
        except AnexoIndisponivel:
            raise _erro_campo("anexo_ids", MSG_ANEXOS) from None
        log.info(
            "solicitacao_criada",
            extra={
                "dados": {
                    "protocolo": resultado.solicitacao.protocolo,
                    "servico": resultado.solicitacao.servico,
                    "repetida": resultado.repetida,
                    "anexos": len(entrada.anexo_ids),
                    "reabertura": entrada.protocolo_origem is not None,
                }
            },
        )
        return CriacaoSolicitacao(self._detalhe(self._completa(resultado.solicitacao)), resultado.repetida)

    def _validar_criacao(self, usuario_id: UUID, entrada: EntradaSolicitacao) -> None:
        # TODO(#298): conferir que conversa_id é uma conversa do próprio usuário (rotas de conversas).
        if not self.catalogo.aceita_solicitacao(entrada.servico):
            raise _erro_campo("servico", MSG_SERVICO)
        if entrada.protocolo_origem is not None:
            origem = self.repositorio.obter_por_protocolo(entrada.protocolo_origem)
            if (
                origem is None
                or origem.usuario_id != usuario_id
                or origem.situacao is not SituacaoSolicitacao.CANCELADA_POR_DECURSO
            ):
                raise _erro_campo("protocolo_origem", MSG_PROTOCOLO_ORIGEM)
        self._validar_anexos(usuario_id, entrada.anexo_ids)

    def _validar_anexos(self, usuario_id: UUID, anexo_ids: Sequence[UUID]) -> None:
        """Cada anexo precisa existir, ser do usuário e estar solto; senão 422 em ``anexo_ids``."""
        for anexo_id in anexo_ids:
            anexo = self.anexos.obter(anexo_id)
            if anexo is None or anexo.usuario_id != usuario_id or anexo.solicitacao_id is not None:
                raise _erro_campo("anexo_ids", MSG_ANEXOS)

    # ---------------------------------------------------------------- complementação
    def complementar(
        self, usuario_id: UUID, protocolo: str, entrada: EntradaComplementacao, chave_idempotencia: str
    ) -> ResultadoComplementacao:
        """Solicitante envia a complementação pedida (``solicitacoes_complementar``).

        Entrada: dono (do token), protocolo, corpo validado e o cabeçalho ``Idempotency-Key``.
        Saída: :class:`ResultadoComplementacao` com o detalhe público (já em ``em_processamento``,
        que o solicitante vê como ``em_analise``); ``repetida=True`` quando a chave já tinha sido
        usada com o mesmo corpo (nada é gravado de novo e o Workflow não deve ser disparado).

        Efeito, numa transação só: ``aguardando_complementacao → em_processamento`` pela máquina
        de estados (histórico + auditoria, ator ``solicitante``), anexos vinculados, ``campos``
        juntados aos anteriores (os novos valem sobre os antigos, chave a chave), texto cifrado na
        resposta do pedido em aberto e a chave de idempotência.

        Ordem: idempotência → posse (404) → situação (409) → campos e anexos (422).

        Erros: ``NaoEncontrado`` (404, inexistente ou de outro dono); ``TransicaoInvalida`` (409,
        fora de ``aguardando_complementacao``, ``situacao_atual`` pública); ``Conflito`` (409,
        chave com outro corpo); ``DadosInvalidos`` (422, anexo indisponível ou campos demais).
        """
        chave = ChaveIdempotencia(
            usuario_id, OPERACAO_COMPLEMENTAR, chave_idempotencia, entrada.hash_corpo(protocolo)
        )
        anterior = self.repositorio.buscar_idempotencia(usuario_id, OPERACAO_COMPLEMENTAR, chave_idempotencia)
        if anterior is not None:
            if anterior.corpo_hash != chave.corpo_hash:
                raise Conflito(MSG_CHAVE_REUSADA)
            return self._repeticao(anterior.recurso_id)

        registro = self._do_dono(usuario_id, protocolo)
        if registro.situacao is not SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO:
            raise conflito_para_solicitante(TransicaoInvalida("", situacao_atual=registro.situacao.value))
        campos = self._juntar_campos(registro, entrada)
        self._validar_anexos(usuario_id, entrada.anexo_ids)
        maquina = MaquinaEstados(self.repositorio.unidade_de_complementacao, _sem_publicacao, self._relogio)
        try:
            with self.repositorio.unidade_de_complementacao() as uow:
                recurso = uow.complementacao.reservar_chave(chave)
                if recurso is not None:  # chamada simultânea com a mesma chave já concluiu
                    return self._repeticao(recurso)
                resultado = maquina.transicionar_na_unidade(
                    uow,
                    registro.id,
                    SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO,
                    SituacaoSolicitacao.EM_PROCESSAMENTO,
                    Ator.solicitante(usuario_id),
                    None,
                    correlation_id_atual.get(),
                    versao_linha_esperada=registro.versao,
                )
                uow.complementacao.gravar(
                    ComplementacaoNova(
                        solicitacao_id=registro.id,
                        usuario_id=usuario_id,
                        chave=chave,
                        texto_cifrado=self.cifrador.cifrar(entrada.texto) if entrada.texto else None,
                        campos_cifrados=campos,
                        campos_alterados=bool(entrada.campos),
                        anexo_ids=entrada.anexo_ids,
                        respondida_em=self._agora(),
                    )
                )
                uow.commit()
        except TransicaoInvalida as erro:
            raise conflito_para_solicitante(erro) from None
        except AnexoIndisponivel:
            raise _erro_campo("anexo_ids", MSG_ANEXOS) from None
        MaquinaEstados.logar(resultado)
        log.info(
            "solicitacao_complementada",
            extra={
                "dados": {
                    "protocolo": registro.protocolo,
                    "texto": entrada.texto is not None,
                    "campos": len(entrada.campos),
                    "anexos": len(entrada.anexo_ids),
                }
            },
        )
        return ResultadoComplementacao(self.obter(usuario_id, protocolo), repetida=False)

    def _repeticao(self, solicitacao_id: UUID) -> ResultadoComplementacao:
        registro = self.repositorio.obter(solicitacao_id)
        if registro is None:  # pragma: no cover - chave sem recurso é erro de persistência
            raise RuntimeError("chave de idempotência sem solicitação")
        return ResultadoComplementacao(self._detalhe(self._completa(registro)), repetida=True)

    def _juntar_campos(self, registro: RegistroSolicitacao, entrada: EntradaComplementacao) -> bytes | None:
        """Campos anteriores + novos (os novos valem), cifrados; ``None`` se ficou vazio."""
        anteriores: dict[str, ValorCampo] = (
            json.loads(self.cifrador.decifrar(registro.campos_cifrados)) if registro.campos_cifrados else {}
        )
        juntos = {**anteriores, **entrada.campos}
        if len(juntos) > MAX_CAMPOS:
            raise _erro_campo("campos", MSG_CAMPOS_DEMAIS)
        if not juntos:
            return None
        return self.cifrador.cifrar(json.dumps(juntos, ensure_ascii=False, sort_keys=True))

    # ---------------------------------------------------------------- consulta
    def listar_minhas(
        self,
        usuario_id: UUID,
        situacoes: frozenset[SituacaoPublica] | None = None,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaResumos:
        """Minhas solicitações (``solicitacoes_listar_minhas``), mais novas primeiro.

        ``situacoes`` já vem convertido para a situação pública (ver
        :func:`~seplag_ia.dominio.situacao_publica.situacoes_publicas_do_filtro`).
        """
        if pagina < 1 or not 1 <= por_pagina <= 100:
            raise ValueError("paginação fora do intervalo")
        internos = estados_internos_de(situacoes) if situacoes else None
        itens, total = self.repositorio.listar_do_usuario(
            usuario_id, internos, por_pagina, (pagina - 1) * por_pagina
        )
        return PaginaResumos(tuple(self._resumo(c) for c in itens), total, pagina, por_pagina)

    def obter(self, usuario_id: UUID, protocolo: str) -> DetalhePublico:
        """Detalhe do protocolo (``solicitacoes_obter``). De outro dono ou inexistente → 404."""
        return self._detalhe(self._completa(self._do_dono(usuario_id, protocolo)))

    def _do_dono(self, usuario_id: UUID, protocolo: str) -> RegistroSolicitacao:
        registro = self.repositorio.obter_por_protocolo(protocolo)
        if registro is None or registro.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_NAO_ENCONTRADA)
        return registro

    # ---------------------------------------------------------------- anexos
    def enviar_anexo(self, usuario_id: UUID, nome: str, conteudo: bytes) -> RegistroAnexo:
        """Valida e guarda um anexo (``anexos_enviar``).

        Mesmo arquivo ainda solto do mesmo dono → o existente; já vinculado → anexo novo.

        Erros: ``ArquivoGrandeDemais`` (413); ``TipoArquivoNaoPermitido`` (422).
        """
        nome_saneado, tipo = validar_arquivo(nome, conteudo)
        anexo = RegistroAnexo(
            id=uuid4(),
            usuario_id=usuario_id,
            nome_arquivo=nome_saneado,
            tipo=tipo,
            tamanho_bytes=len(conteudo),
            sha256=hashlib.sha256(conteudo).hexdigest(),
            criado_em=self._agora(),
        )
        salvo = self.anexos.salvar(anexo, conteudo)
        log.info(
            "anexo_recebido",
            extra={
                "dados": {
                    "tipo": salvo.tipo.value,
                    "tamanho_bytes": salvo.tamanho_bytes,
                    "repetido": salvo is not anexo,
                }
            },
        )
        return salvo

    def obter_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> RegistroAnexo:
        """Metadados de um anexo do usuário (``anexos_obter``). De outro dono ou inexistente → 404."""
        aid = _como_uuid(anexo_id)
        anexo = self.anexos.obter(aid) if aid else None
        if anexo is None or anexo.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        return anexo

    def baixar_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> tuple[RegistroAnexo, bytes]:
        """Original de um anexo do usuário (``anexos_baixar``). De outro dono ou inexistente → 404."""
        anexo = self.obter_anexo(usuario_id, anexo_id)
        conteudo = self.anexos.conteudo(anexo.id)
        if conteudo is None:  # pragma: no cover - metadado sem arquivo é erro de persistência
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        return anexo, conteudo

    def excluir_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> None:
        """Remove um anexo ainda não vinculado (``anexos_excluir``). Vinculado → 409."""
        aid = _como_uuid(anexo_id)
        if aid is None:
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        self.anexos.excluir_nao_vinculado(aid, usuario_id)

    # ---------------------------------------------------------------- projeção pública
    def _agora(self) -> datetime:
        agora = self._relogio()
        if agora.tzinfo is None or agora.utcoffset() is None:
            raise ValueError("o relógio precisa devolver data e hora com fuso")
        return agora.astimezone(UTC)

    def _completa(self, registro: RegistroSolicitacao) -> SolicitacaoCompleta:
        return SolicitacaoCompleta(
            registro,
            tuple(self.repositorio.historico(registro.id)),
            tuple(self.repositorio.pedidos_complementacao(registro.id)),
            self.repositorio.resposta_publicada(registro.id),
        )

    @staticmethod
    def _linha(c: SolicitacaoCompleta) -> list[EventoPublico]:
        eventos = [(SituacaoSolicitacao.RECEBIDA, c.registro.criada_em)]
        eventos += [(h.para, h.ocorrido_em) for h in c.historico]
        return linha_do_tempo_publica(eventos)

    @staticmethod
    def _entrada_na_complementacao(c: SolicitacaoCompleta) -> datetime | None:
        if c.registro.situacao is not SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO:
            return None
        entradas = [
            h.ocorrido_em for h in c.historico if h.para is SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO
        ]
        return entradas[-1] if entradas else None

    @staticmethod
    def _pedido_exibido(c: SolicitacaoCompleta) -> PedidoComplementacaoRegistrado | None:
        """Último pedido **humano** do ciclo atual de complementação, ou ``None``.

        O ciclo atual começa depois da última saída de ``aguardando_complementacao``. Compara com
        a saída (e não com a entrada) porque o pedido é gravado na mesma transação da entrada e
        o horário dele pode ser igual ou um pouco anterior ao da transição.
        """
        if c.registro.situacao is not SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO:
            return None
        humanos = [p for p in c.pedidos if p.humano]
        if not humanos:
            return None
        saidas = [h.ocorrido_em for h in c.historico if h.de is SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO]
        if saidas and humanos[-1].registrado_em <= saidas[-1]:
            return None
        return humanos[-1]

    def _prazo(self, c: SolicitacaoCompleta) -> tuple[date | None, PrazoComplementacao | None]:
        entrada = self._entrada_na_complementacao(c)
        regra = self.catalogo.prazo_complementacao(c.registro.servico)
        if entrada is None or regra is None:
            return None, regra
        return regra.vencimento(entrada), regra

    def _resumo(self, c: SolicitacaoCompleta, linha: Sequence[EventoPublico] | None = None) -> ResumoPublico:
        """``atualizada_em``: o mais recente entre o último evento público, o pedido exibido e a
        resposta publicada exibida (dados visíveis ao solicitante, docs/01 §10.2)."""
        linha = linha if linha is not None else self._linha(c)
        momentos = [linha[-1].quando]
        if (pedido := self._pedido_exibido(c)) is not None:
            momentos.append(pedido.registrado_em)
        if (resposta := self._resposta(c)) is not None:
            momentos.append(resposta.publicada_em)
        registro = c.registro
        return ResumoPublico(
            protocolo=registro.protocolo,
            servico=registro.servico,
            situacao=situacao_publica(registro.situacao),
            prazo=self._prazo(c)[0],
            criada_em=registro.criada_em.astimezone(UTC),
            atualizada_em=max(m.astimezone(UTC) for m in momentos),
        )

    def _pendencias_publicas(self, c: SolicitacaoCompleta) -> tuple[tuple[PendenciaPublica, ...], str | None]:
        pedido = self._pedido_exibido(c)
        if pedido is None:
            return (), None
        prazo, regra = self._prazo(c)
        return _filtrar_pendencias(pedido.pendencias, prazo, regra), pedido.mensagem_ao_solicitante

    @staticmethod
    def _resposta(c: SolicitacaoCompleta) -> RespostaPublica | None:
        registro, publicada = c.registro, c.resposta
        if registro.situacao is not SituacaoSolicitacao.RESPONDIDA or publicada is None:
            return None
        return RespostaPublica(
            protocolo=registro.protocolo,
            categoria=registro.servico,
            minuta_resposta=publicada.minuta_resposta,
            fontes=publicada.fontes,
            pendencias=_filtrar_pendencias(publicada.pendencias, None, None),
            versao=publicada.versao,
            publicada_em=publicada.publicada_em.astimezone(UTC),
        )

    def _detalhe(self, c: SolicitacaoCompleta) -> DetalhePublico:
        registro = c.registro
        linha = self._linha(c)
        pendencias, mensagem = self._pendencias_publicas(c)
        campos: Mapping[str, ValorCampo] = (
            json.loads(self.cifrador.decifrar(registro.campos_cifrados)) if registro.campos_cifrados else {}
        )
        return DetalhePublico(
            resumo=self._resumo(c, linha),
            descricao=self.cifrador.decifrar(registro.descricao_cifrada),
            campos=MappingProxyType(campos),
            anexos=tuple(self.anexos.listar_da_solicitacao(registro.id)),
            linha_do_tempo=tuple(linha),
            pendencias=pendencias,
            mensagem_complementacao=mensagem,
            protocolo_origem=registro.protocolo_origem,
            resposta=self._resposta(c),
        )


def _filtrar_pendencias(
    pendencias: Sequence[PendenciaRegistrada], prazo: date | None, regra: PrazoComplementacao | None
) -> tuple[PendenciaPublica, ...]:
    """Tira as pendências internas (RN06) e acrescenta o prazo calculado e a fonte (ADR-007).

    Sem ``regra`` (orientações da resposta publicada), não há prazo: os três campos de prazo
    ficam ``None``.
    """
    simulacao = regra.prazo_interno_simulacao if regra else None
    fonte = regra.fonte if regra and not simulacao else None
    return tuple(
        PendenciaPublica(p.codigo, p.descricao, prazo, fonte, simulacao)
        for p in pendencias
        if p.codigo not in CODIGOS_INTERNOS
    )


def _sem_publicacao(solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None) -> None:
    """Publicador da máquina na complementação: a cadeia ``→ em_processamento`` nunca publica."""
    raise RuntimeError("a complementação não publica resposta")  # pragma: no cover - defesa


def _erro_campo(campo: str, mensagem: str) -> DadosInvalidos:
    return DadosInvalidos("Confira os campos destacados.", erros=[{"campo": campo, "mensagem": mensagem}])
