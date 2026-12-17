# Cliente LLM com auditoria e custo (`seplag_ia.ia.llm`)

Issue #16 · RF12 · RNF-QUA-04. Todo acesso da IA ao LLM passa por este módulo; nada chama o SDK `openai` direto.

## Peças

| Arquivo | Papel |
|---|---|
| `tipos.py` | Protocolo `ClienteLLM` (`completar`, `completar_estruturado`, `transmitir`, `embeddings`), `Mensagem`, respostas, `FluxoTexto`, `ErroLLM` |
| `openai_cliente.py` | `ClienteOpenAI`: mascaramento de PII antes do envio, timeout por tentativa (30 s) e prazo total por chamada (60 s, inclusive no streaming), até 2 retentativas com backoff exponencial (0,5 s, 1 s), latência, tempo até o primeiro token, `usage` e custo |
| `falso.py` | `ClienteFalso`: determinístico, sem rede, para testes unitários |
| `registro.py` | `RegistroExecucao` (só metadados; `chamada_id` identifica a chamada, `execucao_id` é o da execução do agente/Workflow e entra em `como_execucao(execucao_id)`) e registradores (`RegistradorMemoria`, `RegistradorLog`) |
| `registro_postgres.py` | `RegistradorPostgres`: grava em `audit.chamada_llm` (#100), com o `RegistradorLog` de reserva se o banco falhar; `registrador_padrao(banco)` |
| `precos.py` | `TabelaPrecos` e `TABELA_PADRAO` (conferida em 13/12/2026) |
| `config.py` | `ConfiguracaoLLM` e `carregar_configuracao_llm()` (variáveis de ambiente) |

## Uso

```python
from seplag_ia.ia.llm import ClienteOpenAI, Mensagem, TrechoAcervo, carregar_configuracao_llm
from seplag_ia.ia.carregador_prompts import carregar_prompt

prompt = carregar_prompt("persona_assistente")  # versão mais recente
cliente = ClienteOpenAI(carregar_configuracao_llm())  # injete como ClienteLLM
resp = cliente.completar(
    [
        Mensagem(papel="system", conteudo=prompt.renderizar()),
        Mensagem(papel="user", conteudo=(pergunta, TrechoAcervo(texto=chunk.texto, fonte=chunk.fonte))),
    ],
    prompt_versao=prompt.prompt_versao,  # "persona_assistente@0.1.0"
)
resp.texto
resp.registro.como_execucao(execucao_id)  # campos do Execucao do DicionarioResposta
# várias chamadas na mesma execução: consolidar_execucao(execucao_id, [reg1, reg2])  (soma; None se algum for desconhecido)
```

Streaming: `fluxo = cliente.transmitir(...)`; itere `fluxo`; ao final `fluxo.registro` tem tokens, custo e `primeiro_token_ms`.
Saída estruturada: `cliente.completar_estruturado(msgs, MeuModeloPydantic, prompt_versao=...)`.
Testes: `ClienteFalso(["resposta 1", MeuModelo(...), ErroQualquer()])` (fila) ou `ClienteFalso(lambda chamada: ...)`; as chamadas ficam em `falso.chamadas`.

## Regras

- **Sem conteúdo no registro.** `RegistroExecucao` não tem campo para texto de prompt/resposta. O log JSON (`mensagem="chamada_llm"`) traz só metadados. `prompt_nome` e `prompt_versao` (semver) vão separados no log porque `nome@1.2.3` seria mascarado como e-mail por `core.privacidade.mascarar`.
- **Erros.** Falha definitiva vira `ErroLLM(tipo=<nome da classe>)`, sem a mensagem original do SDK (pode conter trecho do prompt). Saída fora do esquema, recusa, conteúdo vazio ou resposta sem `choices`: `tipo="SaidaInvalida"` (com `sucesso=False` e, se houver `usage`, os tokens gastos). Retentativa só para conexão/timeout, 429 e 5xx; em streaming só antes do primeiro pedaço.
- **O cliente mascara PII** (CONTRIBUTING.md, regra 3; RNF-LGPD-03). Todo texto `str` das mensagens (qualquer papel) e dos `embeddings` passa por `core.privacidade.mascarar()` dentro do `ClienteOpenAI` e do `ClienteFalso`, antes de sair. O único opt-out é explícito: `TrechoAcervo(texto, fonte)`, para trechos do **acervo público institucional** (telefones e e-mails oficiais continuam visíveis). Nas mensagens, o `TrechoAcervo` entra delimitado por `delimitar_nao_confiavel`; nos embeddings, como texto puro. Nunca use `TrechoAcervo` para anexo ou mensagem de usuário.
- **Conteúdo não confiável** (regra 6): use `seplag_ia.ia.delimitador.delimitar_nao_confiavel(texto, fonte)`. Ele gera `<documento_nao_confiavel id="<nonce>" fonte="...">…</documento_nao_confiavel id="<nonce>">`, neutraliza no texto qualquer tag parecida (maiúsculas, espaços, `-`, acentos) e saneia a `fonte`. A persona manda considerar o bloco encerrado só com o mesmo `id`.
- **Prazo total** (`prazo_total_s`, `LLM_PRAZO_TOTAL_S`, padrão 60 s): vale para a chamada inteira, somando tentativas e esperas. Cada tentativa recebe `timeout = min(timeout_s, restante)`, nenhuma espera de backoff estoura o prazo e o streaming é cortado (e o stream do SDK fechado) quando o prazo acaba. Falha por prazo: `ErroLLM(tipo="PrazoEsgotado")`. Pior caso no streaming: `prazo_total_s + timeout_s` (a leitura em andamento tem o próprio timeout), bem abaixo dos 300 s da Vercel.
- **Variáveis de ambiente:** `OPENAI_API_KEY` (só no cliente real), `LLM_MODELO` (padrão `gpt-5.6-luna`), `LLM_MODELO_EMBEDDING` (padrão `text-embedding-3-small`), `LLM_TIMEOUT_S` (30), `LLM_TENTATIVAS_EXTRAS` (2), `LLM_PRAZO_TOTAL_S` (60). A chave é `SecretStr` e nunca aparece em `repr`.
- **Custo.** `custo_usd` = tokens × preço por 1 M (tabela versionada em `precos.py`, `Decimal`, 8 casas). A entrada lida do cache (`prompt_tokens_details.cached_tokens`, registrada em `tokens_entrada_cache`) é cobrada ao preço de cache; sem preço de cache, ao preço de entrada. Modelo fora da tabela: `custo_usd=None` (nunca inventado). Preços conferidos na tabela oficial da OpenAI em 13/12/2026, vigentes desde 30/07/2026 (US$ por 1 M de tokens): `gpt-5.6-luna` 0,20 entrada / 1,20 saída / 0,02 entrada em cache; `gpt-5.6-terra` 2 / 12 (sem preço de cache informado); `text-embedding-3-small` 0,02 entrada (sem custo de saída). A transcrição (cobrada por minuto) continua sem preço. Ao mudar um preço, atualize `VERSAO_TABELA`.
- **Tokens/custo desconhecidos.** Sem `usage` (resposta sem o campo, stream interrompido ou sem o chunk final, chamada que falhou antes de responder), `tokens_*` e `custo_usd` são `None`, nunca 0. Somas (`consolidar_execucao`, painel de custo) devem tratar `None` como "desconhecido", não como gratuito.
- **Qualidade do custo.** Todo registro com custo traz `tabela_precos_versao` e `custo_conferido` (`True` para os modelos da tabela padrão). Uma tabela substituída com `conferido=False` continua sendo calculada, para a medição do RNF-QUA-04 não zerar; relatórios devem sinalizar quando `custo_conferido=False`. Os dois campos também vão no log JSON.
- **Streaming.** O stream do SDK é fechado ao terminar, errar ou quando o consumidor para de iterar.
- **SDK.** `openai>=1.92`: primeira versão com `client.chat.completions.parse` fora do `beta` (changelog do `openai-python`, 1.92.0, "move stream and parse out of beta").
- **Agno não passa por aqui.** O `Agent` do Agno (#54) chama o modelo por conta própria, sem o `ClienteLLM`. Suas chamadas serão registradas por um adaptador "métricas do Agno → `RegistroExecucao`", a decidir no spike #17. O `ClienteLLM` cobre RAG (embeddings), extração, classificação, minutas e resumos.
- **Metas (RNF-QUA-04, RNF-UX-07):** US$ 0,005 por pergunta de chat; primeiro token ≤ 3 s. `primeiro_token_ms` e `custo_usd` do registro permitem medir.

## Persistência em `audit.chamada_llm` (#100)

```python
from seplag_ia.core.banco import banco_da_configuracao
from seplag_ia.ia.llm import ClienteOpenAI, carregar_configuracao_llm, na_execucao, registrador_padrao

registrador = registrador_padrao(banco_da_configuracao(url))  # sem banco: RegistradorLog
cliente = ClienteOpenAI(carregar_configuracao_llm(), registrador=registrador)
with na_execucao(execucao_id) as em_curso:  # as chamadas do bloco apontam para a execução
    ...
em_curso.custo_usd()  # soma de todas; None se alguma tiver custo desconhecido
```

- **Uma linha por chamada**, com `id = chamada_id`. `execucao_id` liga a chamada a `audit.execucao_agente`; chamada avulsa (ex.: indexação do acervo) fica com ele nulo. Se a linha da execução ainda não existir (FK), a chamada é gravada sem o vínculo e o log avisa (`chamada_llm_sem_execucao`): o custo vale mais que o vínculo. Para não perder o vínculo, o chat e o Workflow gravam a execução com `status = em_andamento` no início e a fecham no fim (#218). Como o cliente é compartilhado entre requisições, o vínculo vai num `ContextVar` (`na_execucao`).
- **Só metadados:** `prompt_versao` como `nome@semver`, tokens, custo (`NULL` se desconhecido, nunca 0), `tabela_precos_versao`, `custo_conferido`, latência, primeiro token, tentativas e `correlation_id`.
- **Status:** `ok`, `timeout` (`PrazoEsgotado` ou timeout do SDK) ou `erro`. `erro` guarda só o nome da classe; texto que não seja um nome vira `ErroDesconhecido`, porque mensagem do SDK pode ter dado pessoal.
- **O banco nunca derruba a chamada:** qualquer falha ao gravar loga só o tipo do erro (`falha_registrar_chamada_llm_no_banco`) e entrega o registro ao registrador de reserva (padrão `RegistradorLog`).
- **Operações:** a migração `V202612142000__ia_chamada_llm_operacoes_midia.sql` inclui `ocr` e `transcricao` (extratores do #56) no CHECK de `operacao`.

## Pendências

- Operações assíncronas e transcrição/TTS não estão cobertas (issue própria quando o chat precisar).
