# Solicitação com anexo em PDF (SEP07)

> Protótipo acadêmico, não é canal oficial da SEPLAG-MT. Pessoas, pedidos e números são **fictícios**; as fontes citadas são documentos públicos do acervo.

| Item | Valor |
|---|---|
| Gerado em | 2026-12-15T11:45:42-04:00 |
| Prompt | `classificacao_solicitacao@0.1.0`, `minuta_individual@0.1.0` |
| Modelo | `text-embedding-3-small`, `gpt-5.6-luna` |
| Custo | US$ 0,000833 |
| Como gerar | `python scripts/gerar_exemplos_ia.py` |

| Chamada | Modelo | Prompt | Tokens (entrada / saída) | Custo | Latência |
|---|---|---|---|---|---|
| embeddings | `text-embedding-3-small` | – | 38 / 0 | US$ 0,000001 | 491 ms |
| completar_estruturado | `gpt-5.6-luna` | classificacao_solicitacao@0.1.0 | 678 / 43 | US$ 0,000187 | 1335 ms |
| completar | `gpt-5.6-luna` | minuta_individual@0.1.0 | 1516 / 285 | US$ 0,000645 | 3516 ms |

O Workflow lê o anexo, classifica, monta o dicionário e **para**. A minuta abaixo não foi enviada a ninguém: só uma pessoa pode aprovar (RF09, RN02).

## Pedido (fictício)

- Protocolo: `SEPLAG-2026-000001`
- Serviço: SEP07 (licenças)

> Solicito orientação sobre licença para tratamento da minha saúde, por 10 dias. O atestado está no anexo. Preciso ir à perícia presencialmente?

## Anexo `atestado_ficticio.pdf` (fictício)

```text
ATESTADO MÉDICO (DOCUMENTO FICTÍCIO, SEM VALIDADE)

Paciente: Servidor Fictício de Exemplo
Matrícula: 123456

Atesto, para fins de licença para tratamento de saúde, que o paciente precisa
de afastamento do trabalho por 10 dias, a partir de 14/12/2026.
CID: informado em documento próprio.

Cuiabá, 14 de dezembro de 2026.
Médica Fictícia de Exemplo, CRM-MT 00000
```

## Dados extraídos

| Campo | Valor | Origem |
|---|---|---|
| tipo_licenca | tratamento da própria saúde | descrição do pedido |
| matricula | 123456 | `atestado_ficticio.pdf`, página 1 |
| mes_referencia | 12/2026 | `atestado_ficticio.pdf`, página 1 |

## Verificações

- `RN02:matricula`: atende
- `RN02:tipo_licenca`: atende
- `RN02:anexos`: nao_verificado

## Pendências

Nenhuma.

## Minuta para revisão

Situação: `aguardando_revisao`. Resultado proposto: `orientacao_fornecida`.

> Olá,
>
> Para licença de 10 dias, acesse a Plataforma Digital da Perícia Médica.
> Preencha o formulário e insira o atestado médico, além de exames e encaminhamento, se houver, conforme orientação [1].
> O trecho disponível não informa se é necessária perícia presencial.
> Após o envio, acompanhe a publicação do ato no Diário Oficial pelo site www.iomat.mt.gov.br [1].
> A publicação deverá ocorrer em até 7 dias úteis após o envio dos documentos ou a avaliação médica [1].
>
> Atenciosamente,
> Assistente Virtual SEPLAG-MT (protótipo acadêmico)

## Fontes do dicionário

- **[1] Solicitar Licença para Tratamento da Própria Saúde** (`SEP07-DOC-009`). <https://portal.mt.gov.br/catalog/solicitar-licenca-para-tratamento-da-propria-saude>, acesso em 2026-12-15
  > [O que é este serviço?] Licença concedida ao servidor, com período igual ou superior a 4 (quatro) dias, para tratamento de sua saúde, sem prejuízo da remuneração, mediante atestado ou laudo médico com o Código CID. [Etapas] Atestados iguais ou inferiores a 15 dias - Acessar a Plataforma Digital da Perícia Médica, preencher o formulário e inserir o atestado médico, exames médicos (se houver) e…
- **[2] Instrução Normativa MTPREV — Avaliação Médica Pericial Previdenciária** (`SEP07-DOC-008`). <https://iomat.mt.gov.br/legislacao/diario_oficial/download/36775>, acesso em 2026-12-13
  > [I] I - Quando o servidor atingir o prazo de 24 (vinte e quatro) meses de licença para tratamento de saúde. [Art. 8º] Art. 8º O servidor público civil será aposentado e o militar será reformado, por incapacidade permanente para o trabalho quando for insusceptível de readaptação. [Seção XI, Art. 33, p. 7] Art. 33 O pedido de reconsideração da avaliação médica pericial será admitido no prazo de até…
- **[3] Solicitar Licença para Tratamento da Própria Saúde** (`SEP07-DOC-009`). <https://portal.mt.gov.br/catalog/solicitar-licenca-para-tratamento-da-propria-saude>, acesso em 2026-12-15
  > [Quem pode utilizar este serviço?] Ocupantes de cargos exclusivamente comissionados da administração publica estadual - para as licenças de até 15 (quinze) dias, o período maior que 15 (quinze) dias é concedido pelo INSS - Instituto Nacional de Seguridade Social e estagiários para licenças até 15 dias. [Prioridade de Atendimento] Atestados de 4 a 15 dias: por ordem de inserção na Plataforma…
- **[4] Lei Complementar nº 128, de 11 de julho de 2003 — Dispõe sobre a criação da Coordenadoria Geral de Perícia Médica, no âmbito da Secretaria de Estado de Administração e dá outras providências** (`SEP02-DOC-005`). <https://app1.sefaz.mt.gov.br/Sistema/legislacao/LeiComplEstadual.nsf/9733a1d3f5bb1ab384256710004d4754/09480c73a3d01cbb04256d67004ba525?OpenDocument>, acesso em 2026-12-12
  > [Ementa] Dispõe sobre a criação da Coordenadoria Geral de Perícia Médica, no âmbito da Secretaria de Estado de Administração e dá outras providências. [Art. 2º, II, alínea 'a'] a) perícia médica para fins de posse e exercício em cargo, emprego ou função pública da administração direta, autárquica e fundacional do Estado de Mato Grosso; [Art. 3º] Art. 3º Os benefícios previstos no artigo anterior,…
- **[5] Instrução Normativa nº 004/2024/SEPLAG — Regulamenta os procedimentos para os servidores públicos apresentarem os atestados médicos e altera a Instrução Normativa nº 016/2023/SEPLAG** (`SEP07-DOC-006`). <https://www.indea.mt.gov.br/documents/d/indea/in04-24-atestados-e-afastamentos-pdf>, acesso em 2026-12-13
  > [Preâmbulo, p. 1] CONSIDERANDO o disposto no Decreto nº 550, de 26 de outubro de 2023, que dispõe sobre as competências para realização de Perícias Médicas no âmbito da [Art. 3º, II, p. 2] II - acima de 15 (quinze) dias consecutivos, deverá ser submetido à avaliação pelo Instituto

O dicionário completo está em [`04-solicitacao-pdf.json`](04-solicitacao-pdf.json).
