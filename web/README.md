# web/ — interface Streamlit do Assistente SEPLAG-MT

Protótipo acadêmico: não é canal oficial da SEPLAG-MT. Squad Experiência.

## Como rodar

```bash
# Sem API (dados fictícios de web/mock/): use este modo até a API existir
MOCK=1 streamlit run web/Inicio.py

# Com a API local (uvicorn em :8000)
API_URL=http://localhost:8000 streamlit run web/Inicio.py
```

No Windows (PowerShell): `$env:MOCK="1"; streamlit run web/Inicio.py`.

Com `MOCK=1`, dá para **entrar sozinho** com um dos 7 perfis (docs/01 §5) pela variável
`MOCK_ENTRAR_COMO`. Use uma das 3 visões da demonstração (`cidadao`, `analista`, `gestor`) ou o nome
de um papel do contrato (`solicitante`, `atendente`, `revisor`, `gestor`, `curador_acervo`, `auditor`, `admin`):

```bash
MOCK=1 MOCK_ENTRAR_COMO=analista streamlit run web/Inicio.py
```

Na interface, atendente e revisor aparecem como **Analista** (as 3 visões do protótipo e do PDF:
Cidadão, Analista e Gestor). Os papéis e as permissões da API continuam os de docs/01 §5.

A entrada automática acontece uma vez por sessão do navegador ("Sair da conta" continua funcionando) e
só existe no MOCK, que é recusado com `AMBIENTE=producao`. O rodapé avisa que o modo de teste está ligado.

Com `MOCK=1`, o cadastro, o login com código, a recuperação de senha e o aceite dos termos também
funcionam de ponta a ponta, com dados FICTÍCIOS definidos no `ClienteMock` (`web/cliente_api.py`):

| O quê | Valor fictício |
|---|---|
| Conta pronta | `maria.ficticia@exemplo.gov.br` ou CPF `999.230.123-60` (exemplo do contrato) |
| Conta com aceite de termos pendente (S07) | `termos.pendentes@exemplo.gov.br` |
| Contas da equipe (#215) | `analista.ficticia@exemplo.gov.br` (revisor), `atendente.ficticia@`, `gestor.ficticia@`, `curador.ficticio@`, `auditor.ficticio@` e `admin.ficticio@` (todas `@exemplo.gov.br`) |
| Senha de todas as contas | `ClienteMock.SENHA_FICTICIA` (em `web/cliente_api.py`; nunca aparece nas páginas) |
| Código de verificação (e-mail, 2FA, recuperação) | `ClienteMock.CODIGO_FICTICIO` = `123456` |
| Termo de uso e política vigentes | versão `1.1`, texto FICTÍCIO (`web/mock/termos_vigentes.json`) |

O MOCK simula: cadastro com CPF ou e-mail já usado (mesmo 202, sem revelar; o código nunca confere),
conta ainda não confirmada (401 genérico no login), código errado (401; depois de 5 erros o desafio
deixa de valer), reenvio antes de 60 s (429), 5 senhas erradas seguidas (429 por 60 s) e senha fora
da regra da API (422 no campo da senha, com as mesmas mensagens da API). Regra da senha (#259): 8
caracteres ou mais, com letra maiúscula, número e caractere especial; o medidor, a validação da tela e o
MOCK usam `componentes/senha.py`, que um teste compara com `core/seguranca/senhas.py`. O estado da simulação fica em `st.session_state["mock_estado"]`, sem CPF,
e-mail ou senha em texto.

Para ver as telas de pedido formal (S13–S17, #67) já como cidadão:

```bash
MOCK=1 MOCK_ENTRAR_COMO=cidadao streamlit run web/Inicio.py
```

O MOCK tem solicitações FICTÍCIAS (`web/mock/solicitacoes.json`): para o cidadão, uma de cada caso da
tela (recebida, em análise, precisa da sua ação com pendências e prazo, respondida com resposta e
fontes, encerrada por falta de complementação e cancelada); para os outros perfis, uma em análise,
com protocolo próprio (abrir o de outro perfil dá 404). Protocolos criados começam em
`SEPLAG-AAAA-000500`. Documentos enviados ficam só na memória da sessão (`mock_estado`); a mesma
`Idempotency-Key` com o mesmo corpo devolve a solicitação já criada, como na API.

Para ver o Dashboard (E05, #70) como gestor:

```bash
MOCK=1 MOCK_ENTRAR_COMO=gestor streamlit run web/Inicio.py
```

A API ainda não tem as rotas `GET /v1/dashboard/*`; no MOCK, `painel_mock.py` gera solicitações e
conversas FICTÍCIAS dos últimos 180 dias (determinísticas por data, textos em
`web/mock/painel.json`) e devolve o `ResumoDashboard` e cada `Visualizacao` com os filtros do
contrato. Os totais batem entre si (indicador "Solicitações" = soma de G1 = G2 = G3 = T2). A página
só apresenta o que vem do cliente: não calcula indicador.

Os Relatórios gerenciais (E06/E07, #71) também são do gestor (`relatorio:gerar` e
`relatorio:aprovar`). No MOCK, `relatorio_mock.py` imita as regras do domínio (idempotência,
versões com 409 `versao-desatualizada`, decisões com justificativa, bloqueio da aprovação com
número fora do snapshot, regeração, exportação só em Markdown do aprovado e a situação
`substituida` das versões antigas não decididas) e começa com três
relatórios FICTÍCIOS: um aguardando revisão com duas versões, um com o alerta de número e um
aprovado. O snapshot sai do mesmo gerador do dashboard e a minuta é um texto-modelo (sem LLM).
A RN10 (403 `segregacao-de-funcoes` quando quem editou a versão atual tenta aprová-la) vale no
MOCK e na API real (#202). A tela desabilita "Aprovar" por `pode_aprovar`, que a API e o MOCK
mandam.

O Assistente (S08–S12, #66) funciona no MOCK com um acervo FICTÍCIO (`web/mock/assistente.json`): pergunta
com "posse" ou "licença" recebe uma resposta fictícia com fonte (a de licença traz uma norma revogada); qualquer
outra pergunta recebe o "não encontrei" da S11, com a oferta de pedido formal. A resposta chega em pedaços, como o
SSE da API (`ClienteMock.PAUSA_STREAMING_S`). O cidadão começa com uma conversa de exemplo e uma arquivada. As
`perguntas_exemplo` do catálogo do MOCK (`web/mock/servicos.json`) são copiadas do acervo pesquisado
(`data/acervo/gemini/SEP*.json`, só as `respondivel: true`, até 2 por serviço); um teste confere que nenhuma foi
inventada. A conversa vazia mostra a 1ª de cada serviço em cartões (até 6).
Para ver a fila da equipe (E02) e a mesa de revisão (E03, `?protocolo=`; #68 e #69):

```bash
MOCK=1 MOCK_ENTRAR_COMO=analista streamlit run web/Inicio.py   # ou MOCK_ENTRAR_COMO=auditor (modo leitura)
```

A fila FICTÍCIA (`web/mock/revisao.json`) tem 8 itens com as três faixas de SLA, alertas de
duplicidade e de conteúdo suspeito, itens com e sem responsável e várias situações e serviços. É uma
fila só para toda a equipe; "Atribuir a mim" (só com `minuta:editar`) muda o responsável na sessão.

A mesa completa (E03/E04, #69) também roda no MOCK, com estado na sessão e as regras do domínio:
salvar uma versão nova faz de você o último editor (e o "Aprovar" fica desabilitado, RN10); a versão
desatualizada dá 409; reprovar e pedir correção sem justificativa dão 422; aprovar publica. Os itens
`SEPLAG-2026-000203` e `000205` têm duas versões para ver o diff. Com a API real, o `ClienteHttp`
declara o que o backend ainda não tem e a tela esconde o controle: `diff_disponivel` (sem ele, a web
calcula o diff com `difflib` a partir das duas versões) e `cpf_completo_disponivel` ("Ver CPF
completo..."). `reprocessamento_disponivel` está ligado nos dois clientes (#257): com `minuta:editar`,
"Regerar com IA..." aparece em `em_correcao` e "Tentar processar de novo..." em `erro_processamento`.
Os dois chamam `POST /v1/revisao/{protocolo}/reprocessamento` sem orientação (a API responde 422 se
ela vier, #256; o MOCK também). Depois do 202 a mesa fica aberta em "Em processamento" com o botão
"Atualizar": a nova minuta chega em alguns segundos. Um pedido repetido recebe 409 e a tela avisa que o
pedido pode já ter voltado ao processamento.

Variáveis de ambiente lidas pela web (nenhum segredo):

| Variável | Uso |
|---|---|
| `MOCK` | `1` liga os dados fictícios. Recusado (erro `ConfiguracaoInvalida`) com `AMBIENTE=producao`. |
| `API_URL` | URL base da API (padrão `http://localhost:8000`). Fora de `localhost`/`127.0.0.1`, só `https`. |
| `AMBIENTE` | O mesmo indicador de `seplag_ia.core.config` (`desenvolvimento`, `teste`, `preview`, `producao`). Defina `producao` no deploy da web. |

Testes: `pytest tests/unit/web -q` (AppTest, sem navegador e sem rede).

## Estrutura

| Caminho | O que é |
|---|---|
| `Inicio.py` | Ponto de entrada: preferências e CSS, `st.navigation` (escondido), barra lateral, página atual ou estado de bloqueio, aviso de protótipo. |
| `cliente_api.py` | **Único** ponto de acesso à API (`httpx`), com `MOCK=1`, renovação do token serializada por sessão (lê os tokens do `session_state` a cada chamada; só 400/401/422 no refresh encerram a sessão), `X-Correlation-ID` e erros RFC 7807 em `ErroApi`. |
| `mock/*.json` | Dados fictícios no formato do `contracts/openapi.yaml` (os testes validam). |
| `paginas/` | Uma página por arquivo (`publico_*`, `cidadao_*`, `equipe_*`, `gestao_*`). |
| `componentes/navegacao.py` | Mapa página × permissão × seção (fluxos §3). Python puro. |
| `componentes/layout.py` | Barra lateral na ordem D5, mensagens do topo, estados (sem permissão, erro, em construção). |
| `componentes/acessibilidade.py` | Painel S20 (tamanho do texto, alto contraste, voz, resposta completa) e persistência na URL. |
| `componentes/sessao.py` | Chaves do `st.session_state` (tabela no docstring), login, aceite pendente e saída. |
| `componentes/cpf.py`, `senha.py`, `codigo.py`, `validacao.py`, `texto.py` | Funções puras da entrada (#65): CPF (dígitos verificadores e máscara), medidor de senha, código de 6 dígitos e horário em Cuiabá, validação dos formulários e escape de Markdown para dado da API. |
| `componentes/entrada.py` | Peças de tela de S02–S07: campo com erro no rótulo, resumo de erros, medidor, reenvio e avisos. |
| `componentes/termos.py` | Termo e política vigentes de `GET /v1/termos/vigentes` (lidos uma vez por sessão): versões do aceite (S02, S07) e leitura (link `https` ou texto em expansor). |
| `componentes/visual.py`, `situacao.py`, `formulario.py`, `graficos.py` | Componentes base do design system (#19). |
| `componentes/solicitacoes.py` | Regras puras de S13–S17 (#67): filtros, paginação, datas em Cuiabá, rótulo da pendência, corpo do pedido e da complementação. |
| `componentes/painel.py`, `graficos_painel.py` | Dashboard (#70): formatação dos valores da API, CSV seguro (`;`, vírgula decimal, sem injeção de fórmula), espec de cada gráfico por código e gráficos Altair (cor, traço e forma por série). |
| `painel_mock.py` | Gerador FICTÍCIO das views gold para o `ClienteMock` (só o MOCK usa; a página nunca importa). |
| `componentes/relatorio.py` | Relatório gerencial (#71): rótulos da situação, ações por situação e permissão, motivo do Aprovar desabilitado, justificativa, seções do texto, diff e gráficos a partir do snapshot. Python puro. |
| `relatorio_mock.py` | Relatórios FICTÍCIOS e regras do domínio imitadas para o `ClienteMock` (só o MOCK usa). |
| `componentes/fila.py` | Regras puras de E02/E03 (#68): modo leitura, filtro de prazo, rótulos de alerta, resultado proposto, verificações e tabela de dados extraídos (tudo escapado). |
| `componentes/revisao.py` | Regras puras da mesa (#69): ações por situação e permissão, limites dos formulários, corpos da API, diff com `difflib`, tabela de versões (tudo escapado). |
| `componentes/mesa.py` | Mesa E03/E04 (#69): colunas, abas (Minuta, Fontes, Dicionário, Versões e diferenças, Histórico), editor, barra de decisão e diálogos. |
| `componentes/revisao_comum.py` | Peças comuns da mesa (#69) e do relatório gerencial (#71), unificadas na #203: limite e mensagens da justificativa, mensagens do 422, contagem de linhas do diff (AC-19) e botões Cancelar/confirmar dos diálogos. |
| `componentes/pedido.py`, `documentos.py` | Peças de tela de S13–S17: nome do serviço, situação, campo dinâmico do serviço; envio e lista de documentos. |
| `componentes/chat.py` | Regras puras do Assistente (#66): escape do texto do LLM, perguntas de exemplo (uma por serviço, até 6), ordem das conversas, linha da fonte, leitura dos eventos do streaming e dados da S13 vinda do chat. |
| `estilo/` | Tokens, preferências e CSS do design system. |

Regras: a web não importa `seplag_ia` nem fala com o banco ou com a OpenAI; tokens ficam só em
`st.session_state` (nunca na URL nem em log); conteúdo de usuário ou de documento é mostrado com
`st.text`, nunca com `st.markdown`. Exceções: `TermoVigente.texto_markdown`, que a API publica para
ser mostrado formatado (vai para `st.markdown`, sem HTML), e os balões do chat, que vão para
`st.markdown` depois de `componentes.chat.texto_seguro` (todo o Markdown escapado; só as quebras de
linha ficam). Os únicos links de uma resposta são os das fontes, montados pela web com URL `https` segura.

## Assistente (S08–S12, #66)

- Streaming: `ClienteHttp.mensagens_enviar` pede `Accept: text/event-stream` e lê os eventos `EventoChat` do
  contrato (`inicio`, `delta`…, `citacoes`, `fim`, ou `erro`); a página mostra "Pensando…" até o 1º pedaço e
  usa `st.write_stream`. Com "Esperar a resposta completa para exibir" (S20), a resposta aparece inteira.
- Página em duas colunas: painel "Conversas" (~1/4; "Nova conversa", lista, opções da conversa aberta e
  arquivadas recolhidas) e o chat. No celular o painel desce para baixo do chat (CSS em `estilo/portal.css`).
- Sem pílulas de assunto: o serviço do cartão da S01 (ou as `tags` da conversa aberta) fica em `chat_servico` e
  vai nas `tags` da conversa e da mensagem.
- A conversa aberta fica em `?conversa=<id>` (só o id). As mensagens são relidas da API depois de cada
  resposta; o que o evento `fim` traz e a `Mensagem` não guarda (oferta, serviço sugerido) fica em `chat_extras`.
- "Abrir solicitação formal" chama `pedido.preencher_nova_pelo_chat`: a S13 abre do zero com o serviço
  sugerido (ou o serviço da conversa) e a última pergunta como descrição, e manda `conversa_id` no pedido.
- Sair da conta apaga tudo o que começa com `chat_` na sessão (`sessao.limpar_chat`).

## Como funciona a navegação

- O menu é montado pelas **permissões** de `GET /v1/auth/eu`, não pelo nome do papel (D1).
- Todas as páginas ficam registradas no `st.navigation(position="hidden")`; o menu visível é
  desenhado com `st.page_link` na ordem D5. Por isso uma página sem permissão aberta por link mostra
  "Você não tem acesso a esta área" em vez de sumir.
- A página inicial depende das permissões (D4): fila para a equipe, acervo para o curador,
  assistente para o solicitante, Boas-vindas antes do login.
- Entrada em etapas de uma página (D3): Criar conta (S02 → S03) e Entrar (S04 → S05, S06 em
  paralelo). Com `aceites_pendentes` não vazio depois do login, a única página é Entrar, que mostra a
  S07; o menu some até o aceite, e "Sair" continua disponível. Notificações, Meus dados e Ajuda
  saíram da interface (#201).

## Formulários (wireframes §1.4 e §1.5)

- Erro e ajuda ficam no rótulo (`rotulo_campo`), o erro se repete em `st.caption` abaixo do campo e o
  resumo (`mostrar_resumo_erros`) vem antes do formulário. A web não move o foco.
- Botões ficam ativos: o clique que não pode seguir explica o motivo (ex.: aceite não marcado).
- `autocomplete` conforme a tabela do AC-15 (o `st.text_input` do Streamlit 1.68 aceita o parâmetro).
- Código de 6 dígitos num campo só, colável, `max_chars=12`; espaços e hífens saem antes do envio.
  "Reenviar código" fica sempre ativo, com o horário liberado em `st.info` antes do botão.
- O CPF some da sessão depois do envio e só aparece mascarado (`***.230.123-**`).

## Como adicionar uma página

1. Crie `web/paginas/<area>_<nome>.py`. Comece com um `st.title` único (ou use
   `pagina_em_construcao(titulo, descricao, issue=N)` enquanto a tela não existe). Não chame
   `aplicar_estilo` nem `aviso_prototipo`: o `Inicio.py` já faz isso.
2. Registre a página em `PAGINAS` (`web/componentes/navegacao.py`), na posição do menu, com
   `permissao` (um valor de `x-permissao` do contrato), `secao`, ícone Material e `url_path`.
3. Se a página for de uma seção nova ou mudar o mapa, atualize `docs/ux/fluxos.md` §3.2 e a tabela
   esperada em `tests/unit/web/mapa_fluxos.py`.
4. Chamadas à API: acrescente o método em `cliente_api.py` (no `ClienteApi`, no `ClienteHttp` e no
   `ClienteMock`), o dado fictício em `web/mock/` e a validação contra o schema em
   `tests/unit/web/test_web_cliente_api.py`.
5. Toda tela tem estado vazio, carregando e erro (fluxos §8). Para erro, use `mostrar_erro(...)`.
