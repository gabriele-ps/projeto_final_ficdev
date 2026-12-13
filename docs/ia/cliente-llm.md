# Cliente LLM com auditoria e custo (`seplag_ia.ia.llm`)

Issue #16 · RF12 · RNF-QUA-04. Todo acesso da IA ao LLM passa por este módulo; nada chama o SDK `openai` direto.

## Peças

| Arquivo | Papel |
|---|---|
| `tipos.py` | Protocolo `ClienteLLM` (`completar`, `completar_estruturado`, `transmitir`, `embeddings`), `Mensagem`, respostas, `FluxoTexto`, `ErroLLM` |
| `openai_cliente.py` | `ClienteOpenAI`: timeout (30 s), até 2 retentativas com backoff exponencial (0,5 s, 1 s), latência, tempo até o primeiro token, `usage` e custo |
| `falso.py` | `ClienteFalso`: determinístico, sem rede, para testes unitários |
| `registro.py` | `RegistroExecucao` (só metadados) e registradores (`RegistradorMemoria`, `RegistradorLog`) |
| `precos.py` | `TabelaPrecos` e `TABELA_PADRAO` (**provisória**) |
| `config.py` | `ConfiguracaoLLM` e `carregar_configuracao_llm()` (variáveis de ambiente) |

## Uso

```python
from seplag_ia.ia.llm import ClienteOpenAI, Mensagem, carregar_configuracao_llm
from seplag_ia.ia.prompts import carregar_prompt

prompt = carregar_prompt("persona_assistente")            # versão mais recente
cliente = ClienteOpenAI(carregar_configuracao_llm())      # injete como ClienteLLM
resp = cliente.completar(
    [Mensagem(papel="system", conteudo=prompt.renderizar()),
     Mensagem(papel="user", conteudo=pergunta_mascarada)],
    prompt_versao=prompt.prompt_versao,                   # "persona_assistente@0.1.0"
)
resp.texto
resp.registro.como_execucao()   # campos do Execucao do DicionarioResposta
```

Streaming: `fluxo = cliente.transmitir(...)`; itere `fluxo`; ao final `fluxo.registro` tem tokens, custo e `primeiro_token_ms`.
Saída estruturada: `cliente.completar_estruturado(msgs, MeuModeloPydantic, prompt_versao=...)`.
Testes: `ClienteFalso(["resposta 1", MeuModelo(...), ErroQualquer()])` (fila) ou `ClienteFalso(lambda chamada: ...)`; as chamadas ficam em `falso.chamadas`.

## Regras

- **Sem conteúdo no registro.** `RegistroExecucao` não tem campo para texto de prompt/resposta. O log JSON (`mensagem="chamada_llm"`) traz só metadados. `prompt_nome` e `prompt_versao` (semver) vão separados no log porque `nome@1.2.3` seria mascarado como e-mail por `core.privacidade.mascarar`.
- **Erros.** Falha definitiva vira `ErroLLM(tipo=<nome da classe>)`, sem a mensagem original do SDK (pode conter trecho do prompt). Saída fora do esquema ou recusa: `tipo="SaidaInvalida"`. Retentativa só para conexão/timeout, 429 e 5xx; em streaming só antes do primeiro pedaço.
- **O chamador mascara PII antes** de montar as mensagens (CLAUDE.md, regra 3). O cliente não faz essa limpeza.
- **Variáveis de ambiente:** `OPENAI_API_KEY` (só no cliente real), `LLM_MODELO` (padrão `gpt-5.6-luna`), `LLM_MODELO_EMBEDDING` (padrão `text-embedding-3-small`), `LLM_TIMEOUT_S` (30), `LLM_TENTATIVAS_EXTRAS` (2). A chave é `SecretStr` e nunca aparece em `repr`.
- **Custo.** `custo_usd` = tokens × preço por 1 M (tabela versionada em `precos.py`, `Decimal`, 8 casas). Modelo fora da tabela: `custo_usd=None` (nunca inventado). **Os preços atuais são provisórios e não foram conferidos**; confira na tabela oficial da OpenAI, marque `conferido=True` e atualize `VERSAO_TABELA` antes de usar números no relatório técnico. `gpt-5.6-terra` e a transcrição (cobrada por minuto) ainda não têm preço na tabela.
- **Metas (RNF-QUA-04, RNF-UX-07):** US$ 0,005 por pergunta de chat; primeiro token ≤ 3 s. `primeiro_token_ms` e `custo_usd` do registro permitem medir.

## Pendências

- Persistência em `audit.chamada_llm`: depende das tabelas de auditoria (PR #86). Ver `# TODO(#57)` em `registro.py`; ao existir a tabela, basta um novo `RegistradorExecucao`.
- Operações assíncronas e transcrição/TTS não estão cobertas (issue própria quando o chat precisar).
