"""Rótulos de situação da solicitação e de faixa de SLA (fluxos §6). Python puro, sem Streamlit.

Ícone e texto sempre juntos: a cor é só reforço (RNF-UX-01, WCAG 1.4.1).

- Equipe: recebe `SituacaoSolicitacao` (os 11 estados de docs/01 §10) e vê o nome técnico com
  rótulo legível (fluxos §6.2).
- Solicitante: desde o contrato 1.3.0 a API manda só a `SituacaoPublica` (ADR-006): `recebida`,
  `em_processamento`, `aguardando_complementacao`, `respondida`, `cancelada` e
  `cancelada_por_decurso`. As entradas dos estados internos (`aguardando_revisao`, `em_correcao`,
  `reprovada`, `erro_processamento`, `aprovada`) ficam em `_SOLICITANTE` só como DEFESA: se um
  estado interno escapar, ele aparece como "Em análise" e nunca com o nome técnico (RF06, RF19).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

Publico = Literal["solicitante", "equipe"]


@dataclass(frozen=True)
class RotuloVisual:
    """Como mostrar um estado: texto, ícone Material, token de cor e frase de apoio."""

    texto: str
    icone: str
    cor: str
    apoio: str = ""

    @property
    def como_texto(self) -> str:
        """`:material/icone: Texto`, no formato aceito por `st.markdown` e `st.badge`."""
        return f"{self.icone} {self.texto}"


_EM_ANALISE = RotuloVisual("Em análise", ":material/hourglass_top:", "info", "Estamos analisando seu pedido.")

# Visão do solicitante (fluxos §6.1). `aguardando_complementacao` tem a data no apoio (ver função).
_SOLICITANTE: dict[str, RotuloVisual] = {
    "recebida": RotuloVisual("Recebida", ":material/inbox:", "info", "Recebemos seu pedido."),
    "em_processamento": _EM_ANALISE,
    "aguardando_revisao": _EM_ANALISE,
    "em_correcao": _EM_ANALISE,
    "reprovada": _EM_ANALISE,
    "erro_processamento": _EM_ANALISE,
    "aprovada": _EM_ANALISE,
    "aguardando_complementacao": RotuloVisual(
        "Precisa da sua ação", ":material/assignment_late:", "atencao", "Falta uma informação."
    ),
    "respondida": RotuloVisual("Respondida", ":material/task_alt:", "sucesso", "Sua resposta está pronta."),
    "cancelada": RotuloVisual(
        "Cancelada por você", ":material/cancel:", "neutro", "Você cancelou este pedido."
    ),
    "cancelada_por_decurso": RotuloVisual(
        "Encerrada por falta de complementação",
        ":material/event_busy:",
        "neutro",
        "O prazo para enviar a informação terminou.",
    ),
}

# Visão da equipe (fluxos §6.2): nome técnico com rótulo legível. Ícones definidos neste design system.
_EQUIPE: dict[str, RotuloVisual] = {
    "recebida": RotuloVisual("Recebida", ":material/inbox:", "info"),
    "em_processamento": RotuloVisual("Em processamento", ":material/hourglass_top:", "info"),
    "aguardando_revisao": RotuloVisual("Aguardando revisão", ":material/rate_review:", "atencao"),
    "aprovada": RotuloVisual("Aprovada", ":material/verified:", "sucesso"),
    "respondida": RotuloVisual("Respondida", ":material/task_alt:", "sucesso"),
    "aguardando_complementacao": RotuloVisual(
        "Aguardando complementação", ":material/assignment_late:", "atencao"
    ),
    "erro_processamento": RotuloVisual("Erro no processamento", ":material/error:", "erro"),
    "reprovada": RotuloVisual("Reprovada", ":material/block:", "erro"),
    "em_correcao": RotuloVisual("Em correção", ":material/edit_note:", "atencao"),
    "cancelada_por_decurso": RotuloVisual("Cancelada por decurso", ":material/event_busy:", "neutro"),
    "cancelada": RotuloVisual("Cancelada", ":material/cancel:", "neutro"),
}

SITUACOES: tuple[str, ...] = tuple(_EQUIPE)

# Faixa de SLA (fluxos §6.3).
_SLA: dict[str, RotuloVisual] = {
    "no_prazo": RotuloVisual("No prazo", ":material/schedule:", "sucesso"),
    "vence_d2": RotuloVisual("Vence em até 2 dias", ":material/warning:", "atencao"),
    "vencida": RotuloVisual("Prazo vencido", ":material/error:", "erro"),
}
FAIXAS_SLA: tuple[str, ...] = tuple(_SLA)


def rotulo_situacao(
    situacao: str, publico: Publico = "solicitante", prazo_complementacao: date | None = None
) -> RotuloVisual:
    """Rótulo (ícone + palavra) de uma situação, conforme quem olha.

    Entrada: `situacao` do contrato; `publico` "solicitante" ou "equipe"; `prazo_complementacao`
    (só para o solicitante em `aguardando_complementacao`, vira "Envie até DD/MM/AAAA.").
    Saída: `RotuloVisual`. Levanta `ValueError` para situação ou público desconhecidos, para o
    contrato novo não passar despercebido.
    """
    if publico not in ("solicitante", "equipe"):
        raise ValueError(f"Público desconhecido: {publico!r}")
    tabela = _SOLICITANTE if publico == "solicitante" else _EQUIPE
    if situacao not in tabela:
        raise ValueError(f"Situação desconhecida: {situacao!r}")
    rotulo = tabela[situacao]
    if publico == "solicitante" and situacao == "aguardando_complementacao" and prazo_complementacao:
        data = prazo_complementacao.strftime("%d/%m/%Y")
        return RotuloVisual(rotulo.texto, rotulo.icone, rotulo.cor, f"{rotulo.apoio} Envie até {data}.")
    return rotulo


def rotulo_sla(faixa: str) -> RotuloVisual:
    """Rótulo (ícone + palavra) da faixa de SLA. `ValueError` se a faixa não existir no contrato."""
    if faixa not in _SLA:
        raise ValueError(f"Faixa de SLA desconhecida: {faixa!r}")
    return _SLA[faixa]
