"""Mascaramento de dados pessoais (RNF-LGPD-03, CONTRIBUTING.md §3).

``mascarar()`` troca CPF, e-mail, telefone, matrícula e nomes de pessoas por marcadores
fixos. É usado no log (PII nunca aparece em log) e antes de qualquer chamada ao LLM.
As expressões são lineares (só quantificadores limitados, sem aninhamento ambíguo) para
evitar ReDoS.

**CPF, e-mail e telefone.** Falso positivo aceito: qualquer sequência isolada de 10 ou 11
dígitos (ex.: um *epoch* Unix) é mascarada como telefone ou CPF. Erra para o lado seguro.

**Identificadores (UUID).** Um UUID (8-4-4-4-12 hexadecimais) nunca é mascarado: só o
texto entre UUIDs passa pelas regras (#270). Falso negativo aceito: um texto nesse formato
só de dígitos fica intacto, mas nele não cabe CPF (000.000.000-00) nem telefone com DDD.

**Matrícula.** O acervo (Portal do Servidor, SEPLAG-MT) mostra a matrícula funcional com
6 dígitos ("Nova Matrícula: 123456") e a antiga com 10 ("1234560010"); não há fonte
oficial do formato completo. Suposição conservadora: só é mascarado o número (4 a 16
caracteres, dígitos com ``.``, ``-`` ou ``/``) que vem **logo depois** de "matrícula",
"matricula", "matr." ou "mat." (com "funcional", "nº"/"no"/"n." e ":" opcionais). Números
soltos não são matrícula, para não quebrar protocolo, datas e valores.

* Falso negativo: matrícula sem o rótulo ("sou o 123456"), rótulo a mais de 3 espaços do
  número, ou a segunda de uma lista ("matrículas 123456 e 654321": só a primeira).
* Falso positivo: "mat. 2026" com outro sentido (raro).

**Nomes de pessoas.** Heurística ancorada em contexto: o nome só é mascarado depois de um
marcador ("nome:", "nome completo:", "meu nome é", "me chamo", "Sr./Sra./Srta./Dr./Dra.",
"senhor(a)", "servidor(a)", "colega", "meu chefe", "minha chefe", "meu gestor", "minha
supervisora" etc.), e só as até 5 palavras seguintes com inicial maiúscula (com "da",
"de", "do", "das", "dos" e "e" entre elas). O marcador fica; o nome vira ``[NOME]``.
Uma sequência capitalizada sem marcador **não** é nome ("Secretaria de Estado de
Planejamento", "Portal do Servidor" ficam intactos).

* Falso negativo: nome sem marcador ("falei com Maria Souza"), nome todo em minúsculas,
  apelido ou nome com mais de 5 palavras (o resto fica visível).
* Falso positivo: palavra capitalizada depois do marcador que não é nome ("servidor
  Efetivo"). As mais comuns ficam numa lista de exceções (``_NAO_NOME``); as demais erram
  para o lado seguro.
"""

from __future__ import annotations

import re

MARCADOR_CPF = "[CPF]"
MARCADOR_EMAIL = "[EMAIL]"
MARCADOR_TELEFONE = "[TELEFONE]"
MARCADOR_MATRICULA = "[MATRICULA]"
MARCADOR_NOME = "[NOME]"

# Identificadores técnicos (UUID): não são dados pessoais e precisam sair intactos no log.
# Sem esta proteção, "4c516555-4305-..." tinha "516555-4305" lido como telefone (#270).
_UUID = re.compile(
    r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})"
    r"(?![0-9A-Fa-f-])"
)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
# 000.000.000-00, 000000000-00 ou 11 dígitos seguidos.
_CPF = re.compile(r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{9}-\d{2}|\d{11})(?!\d)")
# (65) 99999-9999, 65 3333-4444, +55 65 99999-9999, 6599999999...
_TELEFONE = re.compile(r"(?<!\d)(?:\+?55[ -]?)?(?:\(\d{2}\)|\d{2})[ -]?9?\d{4}[ -]?\d{4}(?!\d)")
# "matrícula 123456", "Matrícula funcional nº 123456-7", "mat.: 1234560010".
_MATRICULA = re.compile(
    r"((?i:\b(?:matr[ií]cula(?:[ \t]{1,3}funcional)?|matr\.|mat\.)"
    r"[ \t]{0,3}(?:n[º°o.][ \t]{0,2})?[:\-]?[ \t]{0,3}))"
    r"(?<!\d)\d[\d./-]{2,14}\d(?!\d)"
)
# Prefixo (marcador) e nome separados por grupos: o marcador fica, o nome vira [NOME].
_PALAVRA_NOME = r"[A-ZÀ-ÖØ-Þ][a-zß-öø-ÿA-ZÀ-ÖØ-Þ'’-]{1,30}"
_MARCADOR_NOME = (
    r"(?i:\bnome(?:[ \t]{1,2}(?:completo|d[oa][ \t]{1,2}\w{1,20}))?[ \t]{0,2}:"
    r"|\bmeu[ \t]{1,2}nome[ \t]{1,2}[ée]"
    r"|\bme[ \t]{1,2}chamo"
    r"|\b(?:srt?a|sr|dra?)\."
    r"|\bsenhora?"
    r"|\bservidora?"
    r"|\bcolega"
    r"|\b(?:meu|minha)[ \t]{1,2}(?:chefe|chefia|gestora?|superior|supervisora?"
    r"|coordenadora?|diretora?))"
)
_NOME = re.compile(
    # Depois de ":" ou "." o nome pode vir colado ou na linha seguinte (formulário, OCR).
    rf"({_MARCADOR_NOME}(?:[ \t]{{1,3}}|(?<=[:.])(?:[ \t]{{0,3}}\r?\n)?[ \t]{{0,3}}))"
    rf"({_PALAVRA_NOME}(?:[ \t]{{1,2}}(?:(?:d[aeo]s?|e)[ \t]{{1,2}})?{_PALAVRA_NOME}){{0,4}})"
)
# Palavras capitalizadas comuns depois de "servidor", "Sr." etc. que não são nomes.
_NAO_NOME = frozenset(
    {
        "público",
        "pública",
        "efetivo",
        "efetiva",
        "estadual",
        "comissionado",
        "comissionada",
        "aposentado",
        "aposentada",
        "seplag",
        "seplag-mt",
        "mt",
        "estado",
        "secretário",
        "secretária",
        "estatutário",
        "estatutária",
        "contratado",
        "contratada",
        "temporário",
        "temporária",
        "imediato",
        "imediata",
        "sead",
    }
)


def _trocar_nome(m: re.Match[str]) -> str:
    primeira = m.group(2).split()[0]
    if primeira.lower() in _NAO_NOME:
        return m.group(0)
    return m.group(1) + MARCADOR_NOME


def _trocar_matricula(m: re.Match[str]) -> str:
    return m.group(1) + MARCADOR_MATRICULA


def mascarar(texto: str) -> str:
    """Devolve ``texto`` com CPF, e-mail, telefone, matrícula e nomes trocados por marcadores.

    Entrada: qualquer texto (pode ser vazio). Saída: o mesmo texto mascarado.
    A ordem importa: e-mail primeiro, matrícula antes de CPF e telefone (a antiga tem 10
    dígitos e seria lida como telefone), depois CPF, telefone e, por último, nomes.
    UUIDs ficam intactos: só os trechos entre eles são mascarados (#270).
    Regras e limites (falsos positivos e negativos) na docstring do módulo.
    """
    if not texto:
        return texto
    partes = _UUID.split(texto)
    # split com grupo de captura: índices pares são texto livre, ímpares são UUIDs.
    return "".join(p if i % 2 else _mascarar_trecho(p) for i, p in enumerate(partes))


def _mascarar_trecho(texto: str) -> str:
    if not texto:
        return texto
    texto = _EMAIL.sub(MARCADOR_EMAIL, texto)
    texto = _MATRICULA.sub(_trocar_matricula, texto)
    texto = _CPF.sub(MARCADOR_CPF, texto)
    texto = _TELEFONE.sub(MARCADOR_TELEFONE, texto)
    return _NOME.sub(_trocar_nome, texto)


def email_parcial(email: str) -> str:
    """E-mail parcialmente oculto para exibir ao próprio titular (``m***@exemplo.gov.br``).

    Só a primeira letra do usuário e o domínio ficam visíveis. Não use em log: no log,
    use :func:`mascarar` (que troca o e-mail inteiro por ``[EMAIL]``).
    """
    usuario, separador, dominio = email.strip().partition("@")
    if not separador or not usuario or not dominio:
        return "***"
    return f"{usuario[0]}***@{dominio}"
