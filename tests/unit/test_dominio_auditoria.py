"""Cadeia de hash da auditoria (RNF-SEG-12): íntegra, adulterada, removida e reordenada."""

from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest

from seplag_ia.dominio.auditoria import (
    HASH_GENESIS,
    EventoAuditoria,
    json_canonico,
    novo_evento,
    verificar_cadeia,
)


def cadeia(n: int) -> list[EventoAuditoria]:
    eventos: list[EventoAuditoria] = []
    for i in range(n):
        eventos.append(
            novo_evento(
                eventos[-1] if eventos else None,
                tipo="solicitacao.transicao",
                entidade="solicitacao",
                entidade_id=f"00000000-0000-4000-8000-{i:012d}",
                ator_id=None,
                ator_papel="sistema",
                dados={"de": "recebida", "para": "em_processamento", "automatica": False, "motivo": None},
                correlation_id="corr",
                ocorrido_em=f"2026-12-12T15:00:{i:02d}+00:00",
            )
        )
    return eventos


def test_primeiro_evento_parte_do_genesis_e_hash_segue_a_formula() -> None:
    primeiro, segundo = cadeia(2)
    assert primeiro.sequencia == 1 and primeiro.hash_anterior == HASH_GENESIS
    esperado = hashlib.sha256((HASH_GENESIS + json_canonico(primeiro)).encode()).hexdigest()
    assert primeiro.hash == esperado
    assert segundo.sequencia == 2 and segundo.hash_anterior == primeiro.hash


def test_json_canonico_ordenado_sem_espacos_e_sem_os_hashes() -> None:
    texto = json_canonico(cadeia(1)[0])
    assert '"hash' not in texto and ", " not in texto and ": " not in texto
    assert texto.index('"ator_id"') < texto.index('"dados"') < texto.index('"tipo"')


def test_cadeia_integra() -> None:
    eventos = cadeia(5)
    assert verificar_cadeia(eventos).integra
    assert verificar_cadeia(eventos, hash_final_esperado=eventos[-1].hash).integra
    assert verificar_cadeia([]).integra


@pytest.mark.parametrize(
    "campo",
    [
        {"ator_papel": "admin"},
        {"entidade_id": "outro"},
        {"ocorrido_em": "2020-01-01T00:00:00+00:00"},
        {"dados": {"de": "recebida", "para": "respondida", "automatica": False, "motivo": None}},
    ],
)
def test_conteudo_adulterado_e_detectado(campo: dict) -> None:
    eventos = cadeia(4)
    eventos[2] = replace(eventos[2], **campo)
    resultado = verificar_cadeia(eventos)
    assert not resultado.integra and resultado.posicao == 2
    assert resultado.motivo == "hash não confere com o conteúdo"


def test_adulteracao_com_hash_recalculado_quebra_o_elo_seguinte() -> None:
    eventos = cadeia(4)
    adulterado = novo_evento(
        eventos[0],
        tipo="solicitacao.transicao",
        entidade="solicitacao",
        entidade_id="forjado",
        ator_id=None,
        ator_papel="sistema",
        dados={},
        correlation_id=None,
        ocorrido_em="2026-12-12T15:00:01+00:00",
    )
    eventos[1] = adulterado
    resultado = verificar_cadeia(eventos)
    assert not resultado.integra and resultado.posicao == 2


def test_evento_removido_no_meio_e_detectado() -> None:
    eventos = cadeia(5)
    del eventos[2]
    resultado = verificar_cadeia(eventos)
    assert not resultado.integra and resultado.posicao == 2


def test_evento_removido_mesmo_renumerando_e_detectado() -> None:
    eventos = cadeia(5)
    del eventos[2]
    eventos[2:] = [replace(e, sequencia=e.sequencia - 1) for e in eventos[2:]]
    resultado = verificar_cadeia(eventos)
    assert not resultado.integra and resultado.posicao == 2
    assert resultado.motivo == "hash_anterior não aponta para o evento anterior"


def test_eventos_reordenados_sao_detectados() -> None:
    eventos = cadeia(5)
    eventos[1], eventos[3] = eventos[3], eventos[1]
    resultado = verificar_cadeia(eventos)
    assert not resultado.integra and resultado.posicao == 1


def test_remocao_do_ultimo_so_e_detectada_com_hash_final_guardado() -> None:
    eventos = cadeia(4)
    final = eventos[-1].hash
    truncada = eventos[:-1]
    assert verificar_cadeia(truncada).integra  # limitação documentada
    resultado = verificar_cadeia(truncada, hash_final_esperado=final)
    assert not resultado.integra and resultado.posicao == 3


def test_primeiro_evento_com_genesis_errado_e_detectado() -> None:
    eventos = cadeia(2)
    eventos[0] = replace(eventos[0], hash_anterior="f" * 64)
    assert verificar_cadeia(eventos).posicao == 0


def test_dados_sao_mascarados_e_so_escalares() -> None:
    # Dados FICTÍCIOS
    evento = novo_evento(
        None,
        tipo="t",
        entidade="solicitacao",
        entidade_id="x",
        ator_id=None,
        ator_papel="sistema",
        dados={"motivo": "CPF 99998224799 e maria@exemplo.com", "n": 1, "ok": True, "nada": None},
        correlation_id=None,
        ocorrido_em="2026-12-12T15:00:00+00:00",
    )
    assert evento.dados == {"motivo": "CPF [CPF] e [EMAIL]", "n": 1, "ok": True, "nada": None}
    assert "99998224799" not in json_canonico(evento)
    with pytest.raises(TypeError, match="escalares"):
        novo_evento(
            None,
            tipo="t",
            entidade="e",
            entidade_id="x",
            ator_id=None,
            ator_papel="sistema",
            dados={"aninhado": {"cpf": "x"}},  # type: ignore[dict-item]
            correlation_id=None,
            ocorrido_em="",
        )


def test_evento_e_imutavel_e_hashable() -> None:
    evento = cadeia(1)[0]
    with pytest.raises(AttributeError):
        evento.hash = "x"  # type: ignore[misc]
    assert isinstance(hash(evento), int)
