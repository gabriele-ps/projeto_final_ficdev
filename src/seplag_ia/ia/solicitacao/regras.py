"""Parâmetros da IA para classificar e extrair (vindos de ``seplag-inteligente/backend/regras_negocio.py``).

**Parâmetro interno da simulação**, sem fonte legal: servem para a IA saber que campos procurar
e que palavras indicam cada serviço. Quando o catálogo (``config/dominio/servicos.json``) trouxer
``campos_obrigatorios`` de um serviço, eles **prevalecem** sobre :data:`CAMPOS_ESPERADOS`.
Hoje os dois têm os mesmos campos nos serviços com solicitação formal (#44, há teste).
"""

from __future__ import annotations

from typing import Final

CAMPOS_ESPERADOS: Final[dict[str, tuple[str, ...]]] = {
    "SEP01": ("concurso",),
    "SEP02": ("concurso",),
    "SEP03": ("matricula", "mes_referencia"),
    "SEP04": ("matricula", "mes_referencia"),
    "SEP05": ("matricula", "ano_calendario"),
    "SEP06": ("matricula",),
    "SEP07": ("matricula", "tipo_licenca"),
    "SEP08": ("matricula",),
    "SEP09": ("matricula",),
    "SEP10": ("numero_processo",),
    "GERAL": (),
}

PALAVRAS: Final[dict[str, tuple[str, ...]]] = {
    "SEP01": ("concurso", "edital", "seletivo", "nomeacao", "classificacao", "sies", "aprovado"),
    "SEP02": ("posse", "nomeado", "nomeada", "empossado", "tomar posse", "exame admissional"),
    "SEP03": ("remuneracao", "salario", "ficha financeira", "pagamento", "vencimento", "subsidio"),
    "SEP04": ("holerite", "contracheque", "contra-cheque", "demonstrativo de pagamento"),
    "SEP05": ("cedula c", "rendimentos", "imposto de renda", "irpf", "informe de rendimentos"),
    "SEP06": ("progressao", "classe", "nivel", "enquadramento", "promocao"),
    "SEP07": ("licenca", "ferias", "afastamento", "premio", "licenca-premio"),
    "SEP08": ("consignado", "consignacao", "consignavel", "margem", "emprestimo", "cartao consignado"),
    "SEP09": ("recadastramento", "atualizacao cadastral", "cadastro", "dados cadastrais", "endereco"),
    "SEP10": ("andamento", "processo", "protocolo", "requerimento", "sigadoc", "tramitacao"),
}

ROTULOS: Final[dict[str, str]] = {
    "matricula": "número da matrícula funcional",
    "mes_referencia": "mês de referência (mês/ano)",
    "ano_calendario": "ano-calendário",
    "tipo_licenca": "tipo de licença pedida",
    "consignataria": "nome do banco ou consignatária",
    "numero_processo": "número do processo ou protocolo",
    "concurso": "nome ou número do concurso/edital",
}

DESCRICAO_MINIMA_CARACTERES: Final = 20
CONFIANCA_MINIMA_DIVERGENCIA: Final = 0.6
