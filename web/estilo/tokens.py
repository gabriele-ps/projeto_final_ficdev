"""Tokens do design system (cores, espaçamento, tipografia) e funções de contraste WCAG.

Fonte única das cores: `.streamlit/config.toml`, o CSS (`estilo.css`) e a documentação repetem estes
valores, e `tests/unit/web/test_web_tokens.py` confere que continuam iguais e que todo par de
cores tem contraste suficiente (texto >= 4,5:1; componentes e foco >= 3:1).

Sem dependências externas: a luminância relativa é calculada aqui (WCAG 2.2, 1.4.3 e 1.4.11).
"""

from __future__ import annotations

from dataclasses import dataclass

# Camada normal (tema claro): cores do protótipo SEPLAG Inteligente (docs/ux/prototipo/, #124).
# Chaves em português sem acento, valores em #RRGGBB.
NORMAL: dict[str, str] = {
    "texto": "#253047",
    "texto_suave": "#687185",
    "fundo": "#F5F6FA",
    "fundo_secundario": "#FFFFFF",
    "primaria": "#293273",  # azul do protótipo aprovado (#124), família do azul institucional
    "texto_sobre_primaria": "#FFFFFF",
    "primaria_escura": "#1E2559",  # hover e destaques sobre o azul
    "borda_suave": "#DCE1EA",  # contorno decorativo de cartões (não é borda de controle)
    "menu_fundo": "#293273",  # cabeçalho e menu lateral azuis
    "menu_texto": "#FFFFFF",
    "foco_sobre_primaria": "#FFFFFF",  # anel de foco sobre o azul
    "link": "#293273",
    "borda": "#6B7785",
    "foco": "#0B57D0",
    "sucesso": "#1B6B3A",
    "atencao": "#875C17",
    "erro": "#B3261E",
    "info": "#293273",
    "neutro": "#4A5563",
    "fundo_sucesso": "#E8F0EB",
    "fundo_atencao": "#FFF3D9",
    "fundo_erro": "#F7E9E8",
    "fundo_info": "#EDF0F8",
    "fundo_neutro": "#EEF1F4",
}

# Camada de alto contraste (S20). Mesmas chaves; todos os textos >= 7:1 (AAA) e bordas pretas.
ALTO_CONTRASTE: dict[str, str] = {
    "texto": "#000000",
    "texto_suave": "#262626",
    "fundo": "#FFFFFF",
    "fundo_secundario": "#F2F2F2",
    "primaria": "#141A5C",
    "texto_sobre_primaria": "#FFFFFF",
    "primaria_escura": "#0B0F3A",
    "borda_suave": "#000000",
    "menu_fundo": "#141A5C",
    "menu_texto": "#FFFFFF",
    "foco_sobre_primaria": "#FFFFFF",
    "link": "#141A5C",
    "borda": "#000000",
    "foco": "#0000CC",
    "sucesso": "#0B4F26",
    "atencao": "#5C3200",
    "erro": "#8C0000",
    "info": "#141A5C",
    "neutro": "#262626",
    "fundo_sucesso": "#FFFFFF",
    "fundo_atencao": "#FFFFFF",
    "fundo_erro": "#FFFFFF",
    "fundo_info": "#FFFFFF",
    "fundo_neutro": "#FFFFFF",
}

CAMADAS: dict[str, dict[str, str]] = {"normal": NORMAL, "alto_contraste": ALTO_CONTRASTE}

# Faixa de SLA (contrato FaixaSla) -> token semântico (fluxos §6.3).
COR_SLA: dict[str, str] = {"no_prazo": "sucesso", "vence_d2": "atencao", "vencida": "erro"}

# Espaçamento e tipografia em rem (o texto cresce junto com a escolha de tamanho do usuário).
ESPACO: dict[str, str] = {"xs": "0.25rem", "sm": "0.5rem", "md": "1rem", "lg": "1.5rem", "xl": "2rem"}
TIPOGRAFIA: dict[str, str] = {
    "pequeno": "0.875rem",  # legendas: nunca menos que isto
    "corpo": "1rem",
    "destaque": "1.125rem",
    "subtitulo": "1.25rem",
    "titulo": "1.75rem",
}
# Fonte do protótipo aprovado (Segoe UI), com equivalentes de sistema: nenhuma fonte é baixada de fora.
FONTE: str = "Segoe UI, Calibri, Carlito, Arial, sans-serif"
RAIO: str = "0.375rem"  # 6 px: botões e campos (protótipo)
RAIO_CARTAO: str = "0.5625rem"  # 9 px: cartões e painéis (protótipo)
ALTURA_CABECALHO: str = "4.5rem"  # faixa azul fixa do topo
FOCO_ESPESSURA: str = "3px"
FOCO_DESLOCAMENTO: str = "2px"
ALVO_MINIMO: str = "2.5rem"  # >= 24 px de CSS em qualquer escala (WCAG 2.5.8)

# Tamanho do texto (S20): percentual do tamanho base do navegador aplicado ao <html>.
ESCALA_TEXTO: dict[str, int] = {"normal": 100, "grande": 125, "muito_grande": 150}


@dataclass(frozen=True)
class ParContraste:
    """Par de tokens que aparece junto na tela e o contraste mínimo exigido."""

    primeiro_plano: str
    fundo: str
    minimo: float
    uso: str


# Texto: 4,5:1 (1.4.3). Componentes, bordas e foco: 3:1 (1.4.11, 2.4.13).
PARES: tuple[ParContraste, ...] = (
    ParContraste("texto", "fundo", 4.5, "texto do corpo"),
    ParContraste("texto", "fundo_secundario", 4.5, "texto na barra lateral e em cartões"),
    ParContraste("texto_suave", "fundo", 4.5, "st.caption, ajudas e textos de apoio"),
    ParContraste("texto_suave", "fundo_secundario", 4.5, "st.caption na barra lateral"),
    ParContraste("texto_sobre_primaria", "primaria", 4.5, "texto branco no botão primário"),
    ParContraste("texto_sobre_primaria", "primaria_escura", 4.5, "texto branco sobre o azul escuro (hover)"),
    ParContraste("menu_texto", "menu_fundo", 4.5, "itens do menu lateral e do cabeçalho"),
    ParContraste("foco_sobre_primaria", "menu_fundo", 3.0, "anel de foco no menu e no cabeçalho"),
    ParContraste("link", "fundo", 4.5, "links no corpo"),
    ParContraste("link", "fundo_secundario", 4.5, "links na barra lateral"),
    ParContraste("sucesso", "fundo", 4.5, "texto de sucesso e SLA no prazo"),
    ParContraste("atencao", "fundo", 4.5, "texto de atenção e SLA vence em até 2 dias"),
    ParContraste("erro", "fundo", 4.5, "texto de erro e SLA vencido"),
    ParContraste("info", "fundo", 4.5, "texto informativo"),
    ParContraste("neutro", "fundo", 4.5, "situação neutra (cancelada)"),
    ParContraste("sucesso", "fundo_sucesso", 4.5, "selo de sucesso"),
    ParContraste("atencao", "fundo_atencao", 4.5, "selo de atenção"),
    ParContraste("erro", "fundo_erro", 4.5, "selo de erro"),
    ParContraste("info", "fundo_info", 4.5, "selo informativo"),
    ParContraste("neutro", "fundo_neutro", 4.5, "selo neutro"),
    ParContraste("texto", "fundo_sucesso", 4.5, "texto do st.success"),
    ParContraste("texto", "fundo_atencao", 4.5, "texto do st.warning e selo de protótipo (ADR-008)"),
    ParContraste("texto", "fundo_erro", 4.5, "texto do st.error"),
    ParContraste("texto", "fundo_info", 4.5, "texto do st.info"),
    ParContraste("borda", "fundo", 3.0, "borda de campos e botões"),
    ParContraste("borda", "fundo_secundario", 3.0, "borda de campos na barra lateral"),
    ParContraste("primaria", "fundo", 3.0, "botão primário contra a página"),
    ParContraste("foco", "fundo", 3.0, "anel de foco no corpo"),
    ParContraste("foco", "fundo_secundario", 3.0, "anel de foco na barra lateral"),
    ParContraste("primaria", "fundo_info", 4.5, "cartão de serviço e cabeçalho em hover"),
    ParContraste("foco", "fundo_info", 3.0, "anel de foco no cartão em hover"),
)


def _rgb(cor: str) -> tuple[int, int, int]:
    """Converte '#RRGGBB' em (r, g, b). Levanta ValueError se o formato for outro."""
    if len(cor) != 7 or not cor.startswith("#"):
        raise ValueError(f"Cor inválida (use #RRGGBB): {cor!r}")
    return int(cor[1:3], 16), int(cor[3:5], 16), int(cor[5:7], 16)


def luminancia_relativa(cor: str) -> float:
    """Luminância relativa WCAG de uma cor '#RRGGBB' (0 = preto, 1 = branco)."""

    def canal(valor: int) -> float:
        c = valor / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (canal(v) for v in _rgb(cor))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def razao_contraste(cor_a: str, cor_b: str) -> float:
    """Razão de contraste WCAG (1 a 21) entre duas cores, em qualquer ordem."""
    maior, menor = sorted((luminancia_relativa(cor_a), luminancia_relativa(cor_b)), reverse=True)
    return (maior + 0.05) / (menor + 0.05)


def medir_pares(camada: str) -> list[tuple[ParContraste, float]]:
    """Mede todos os `PARES` na camada ('normal' ou 'alto_contraste'). Usado nos testes e na doc."""
    cores = CAMADAS[camada]
    return [(par, razao_contraste(cores[par.primeiro_plano], cores[par.fundo])) for par in PARES]
