# Chat: resposta com citação

> Protótipo acadêmico, não é canal oficial da SEPLAG-MT. Pessoas, pedidos e números são **fictícios**; as fontes citadas são documentos públicos do acervo.

| Item | Valor |
|---|---|
| Gerado em | 2026-12-15T11:45:42-04:00 |
| Prompt | `rag_resposta@0.2.0` |
| Modelo | `text-embedding-3-small`, `gpt-5.6-luna` |
| Custo | US$ 0,001376 |
| Como gerar | `python scripts/gerar_exemplos_ia.py` |

| Chamada | Modelo | Prompt | Tokens (entrada / saída) | Custo | Latência |
|---|---|---|---|---|---|
| embeddings | `text-embedding-3-small` | – | 16 / 0 | US$ 0,000000 | 367 ms |
| completar | `gpt-5.6-luna` | rag_resposta@0.2.0 | 2425 / 181 | US$ 0,000702 | 3662 ms |
| embeddings | `text-embedding-3-small` | – | 28 / 0 | US$ 0,000001 | 415 ms |
| completar | `gpt-5.6-luna` | rag_resposta@0.2.0 | 2200 / 194 | US$ 0,000673 | 2864 ms |

O código confere se cada `[n]` existe entre os trechos enviados ao modelo (RF05).

## SEP04

**Pergunta:** Onde eu tiro meu holerite de servidor do estado pela internet?

**Resposta:**

> Você pode emitir o holerite pela internet pelo **Portal do Servidor**: https://servicos.seplag.mt.gov.br/portalservidor. Acesse com seu login do MT Login ou Gov.br e selecione **“Consultar Holerite”**; depois escolha ano, mês e folha. [1][5]
>
> Também é possível usar o aplicativo **MT Cidadão**, acessando **Portal do Servidor > Emitir Holerite**. [1]

Teve evidência no acervo: **sim**. Ofereceu abrir solicitação: **não**.

**Fontes citadas:**

- **[1] Emitir Holerite de Servidor Público do Poder Executivo de Mato Grosso** (`SEP04-DOC-001`). <https://portal.mt.gov.br/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso>, acesso em 2026-12-15
  > [O que é este serviço?] Emissão do holerite, contendo informações de pagamentos realizados ao servidor. [Quais as etapas para realizar este serviço? — Atendimento Aplicativo MT Cidadão] Passo 1 - Baixe o aplicativo MT Cidadão. Passo 2 - Acesse o aplicativo utilizando as credenciais do MTlogin ou Govbr. Passo 3 - Altere o perfil para "servidor". Passo 4 - Acesse a aba Portal do Servidor. Passo 5 -…
- **[5] Emitir Holerite de Servidor Público do Poder Executivo de Mato Grosso** (`GERAL-DOC-015`). <https://portal.mt.gov.br/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso>, acesso em 2026-12-15
  > [Seção "Exigências para realizar o serviço?" (emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso)] Para o atendimento online: Acesso ao Portal do Servidor. Para o atendimento presencial: CPF e documento de identificação. No caso de representante legal, conforme o caso: * Certidão de nascimento do beneficiário menor; * Documento de comprovação da representação tutela ou…

## SEP07

**Pergunta:** Peguei um atestado de 10 dias com CID, preciso ir presencialmente na perícia da SEPLAG?

**Resposta:**

> Para atestado de 10 dias com CID, o acervo orienta acessar a Plataforma Digital da Perícia Médica e inserir o atestado e os demais documentos, se houver [1]. O acervo não confirma se também é necessário comparecer presencialmente.

Teve evidência no acervo: **sim**. Ofereceu abrir solicitação: **não**.

**Fontes citadas:**

- **[1] Solicitar Licença para Tratamento da Própria Saúde** (`SEP07-DOC-009`). <https://portal.mt.gov.br/catalog/solicitar-licenca-para-tratamento-da-propria-saude>, acesso em 2026-12-15
  > [O que é este serviço?] Licença concedida ao servidor, com período igual ou superior a 4 (quatro) dias, para tratamento de sua saúde, sem prejuízo da remuneração, mediante atestado ou laudo médico com o Código CID. [Etapas] Atestados iguais ou inferiores a 15 dias - Acessar a Plataforma Digital da Perícia Médica, preencher o formulário e inserir o atestado médico, exames médicos (se houver) e…
