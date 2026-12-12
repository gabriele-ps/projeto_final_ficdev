"""Textos sintéticos. São perguntas e pedidos genéricos; nenhum afirma algo sobre a SEPLAG."""

from __future__ import annotations

MARCA = "[FICTÍCIO]"

PRIMEIROS_NOMES = (
    "Ana", "Bento", "Clara", "Davi", "Elisa", "Fábio", "Gilda", "Heitor", "Inês", "Joana", "Kátia", "Lauro",
    "Mirela", "Nuno", "Olívia", "Paulo", "Quitéria", "Rui", "Sônia", "Téo", "Úrsula", "Vítor", "Yara", "Zeca",
)  # fmt: skip
# Palavras comuns no lugar de sobrenomes, para não formar o nome de uma pessoa real.
COMPLEMENTOS = (
    "Aurora", "Brisa", "Cometa", "Delta", "Estrela", "Farol", "Girassol", "Horizonte", "Ipê", "Jangada",
    "Lanterna", "Mosaico", "Nuvem", "Orvalho", "Pêndulo", "Quartzo", "Riacho", "Sereno", "Trilha", "Vento",
)  # fmt: skip

TITULOS = {
    "SEP01": "Dúvida sobre concurso",
    "SEP02": "Dúvida sobre posse",
    "SEP03": "Dúvida sobre remuneração",
    "SEP04": "Dúvida sobre holerite",
    "SEP05": "Dúvida sobre rendimentos",
    "SEP06": "Dúvida sobre progressão",
    "SEP07": "Dúvida sobre licença",
    "SEP08": "Dúvida sobre consignação",
    "SEP09": "Dúvida sobre cadastro",
    "SEP10": "Andamento de pedido",
    "GERAL": "Dúvida geral",
}

PERGUNTAS = {
    "SEP01": (
        "Onde encontro os editais de concurso?",
        "Como sei se um concurso ainda está válido?",
        "Como acompanho a convocação dos aprovados?",
    ),
    "SEP02": (
        "Quais documentos preciso levar para a posse?",
        "Posso pedir mais prazo para tomar posse?",
        "O que acontece depois da nomeação?",
    ),
    "SEP03": (
        "Onde vejo a tabela de remuneração da minha carreira?",
        "Como entendo as parcelas da minha remuneração?",
        "Quem pode me explicar uma diferença de valor?",
    ),
    "SEP04": (
        "Como consulto meu holerite?",
        "Não consigo abrir meu holerite, o que faço?",
        "Como vejo holerites de meses anteriores?",
    ),
    "SEP05": (
        "Onde pego meu comprovante de rendimentos?",
        "Meu comprovante de rendimentos veio com erro, o que faço?",
    ),
    "SEP06": (
        "Como peço progressão na carreira?",
        "Preciso de documentos para pedir progressão?",
        "Como acompanho meu pedido de progressão?",
    ),
    "SEP07": (
        "Como peço uma licença?",
        "Preciso de documentos para pedir licença?",
        "Posso mudar a data de uma licença já pedida?",
    ),
    "SEP08": (
        "Onde consulto minha margem consignável?",
        "Como contesto um desconto consignado?",
    ),
    "SEP09": (
        "Como atualizo meu endereço no cadastro?",
        "Como corrijo um dado pessoal no cadastro?",
        "Como incluo um dependente no cadastro?",
    ),
    "SEP10": (
        "Como está o andamento do meu pedido?",
        "Meu protocolo já foi analisado?",
    ),
    "GERAL": (
        "Quais são os canais de atendimento?",
        "Como meus dados pessoais são tratados?",
    ),
}

PEDIDOS = {
    "SEP01": ("Peço informação sobre a situação de um concurso.", "Peço acesso ao resultado de uma etapa."),
    "SEP02": (
        "Peço orientação sobre os documentos para a posse.",
        "Peço análise de mais prazo para a posse.",
    ),
    "SEP03": ("Peço explicação sobre uma parcela da remuneração.", "Peço revisão de um valor recebido."),
    "SEP04": ("Peço ajuda para acessar o holerite.", "Peço esclarecimento sobre um item do holerite."),
    "SEP05": ("Peço correção do comprovante de rendimentos.", "Peço orientação para obter o comprovante."),
    "SEP06": ("Peço análise da minha progressão funcional.", "Peço revisão da data da minha progressão."),
    "SEP07": ("Peço uma licença.", "Peço alteração do período de uma licença."),
    "SEP08": ("Peço orientação sobre um desconto consignado.", "Peço verificação da margem consignável."),
    "SEP09": ("Peço atualização do endereço no cadastro.", "Peço correção de um dado do cadastro."),
    "GERAL": (
        "Peço informação sobre os canais de atendimento.",
        "Peço informação sobre o uso dos meus dados.",
    ),
}
DETALHES = (
    "Já tentei resolver pelo chat.",
    "É a primeira vez que faço este pedido.",
    "Prefiro receber a resposta por e-mail.",
    "Preciso da resposta para organizar meus documentos.",
    "Posso enviar mais informações, se for necessário.",
)

RESPOSTA_COM_FONTE = f"{MARCA} Resposta de teste com citação. Não contém orientação real."
RESPOSTA_SEM_FONTE = f"{MARCA} Não encontrei essa informação no acervo. Você pode abrir uma solicitação."
RESPOSTA_BLOQUEADA = f"{MARCA} Não posso ajudar com esse pedido."
MINUTA = f"{MARCA} Minuta de teste, sem orientação real."
TRECHO = f"{MARCA} Trecho de teste, sem conteúdo normativo."

JUSTIFICATIVAS = {
    "reprovar": ("A minuta não responde ao que foi pedido.", "A fonte citada não sustenta a resposta."),
    "corrigir": ("Deixar o texto mais simples.", "Detalhar melhor o próximo passo."),
    "complementar": ("Documento ilegível.", "Falta informar o período do pedido."),
}
