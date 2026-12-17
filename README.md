# Assistente Inteligente SEPLAG-MT

[![ci](https://github.com/gabriele-ps/projeto_final_ficdev/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/gabriele-ps/projeto_final_ficdev/actions/workflows/ci.yml)

> **Protótipo acadêmico** do projeto final do curso FIC Dev — Programador de Sistemas com IA. **Não é canal oficial da SEPLAG-MT.** Todos os dados pessoais são fictícios.

Aplicação web com IA para orientar cidadãos e servidores sobre os serviços da Secretaria de Estado de Planejamento e Gestão de Mato Grosso: chat com respostas **fundamentadas em fontes oficiais** (RAG com citações), solicitações com protocolo, minutas de resposta com **revisão humana obrigatória**, dashboards e relatório gerencial.

| | |
|---|---|
| **Stack** | Python 3.12 · FastAPI · Streamlit · Agno · OpenAI · PostgreSQL 16 + pgvector · Docker |
| **Execução** | Local, com Docker Compose (Postgres + pgvector), API em `:8000` e web em `:8501`. O PDF pede configuração reproduzível, não deploy (ver [`docs/05`](docs/05-plano-mvp-e-continuidade.md)) |

## Comece por aqui
1. [`docs/00-LEIA-PRIMEIRO.md`](docs/00-LEIA-PRIMEIRO.md): instalação (Linux, Windows/WSL2, macOS)
2. [`docs/01-requisitos-e-regras.md`](docs/01-requisitos-e-regras.md): requisitos, regras de negócio, perfis, estados
3. [`docs/02-arquitetura-e-fluxogramas.md`](docs/02-arquitetura-e-fluxogramas.md): arquitetura e todos os fluxogramas
4. [`docs/03-git-e-coordenacao.md`](docs/03-git-e-coordenacao.md): branches, commits, PRs, coordenação entre squads
5. [`CONTRIBUTING.md`](CONTRIBUTING.md): regras de engenharia do projeto
6. [`docs/testes/matriz.md`](docs/testes/matriz.md): matriz de testes; evidências em [`docs/evidencias/`](docs/evidencias/F0/06-ci-e-qualidade.md)
7. [`docs/05-plano-mvp-e-continuidade.md`](docs/05-plano-mvp-e-continuidade.md): o que entra na entrega e o que ficou de fora
8. [`docs/ia/roteiro-demo.md`](docs/ia/roteiro-demo.md): roteiro da demonstração, com um arquivo fictício por formato em [`data/exemplos/`](data/exemplos/LEIA.md)
9. [`docs/checklist-entrega.md`](docs/checklist-entrega.md): onde está cada entregável do PDF; conferências item a item em [`docs/evidencias/F4/conferencia-banca.md`](docs/evidencias/F4/conferencia-banca.md), [`conferencia-banca-2.md`](docs/evidencias/F4/conferencia-banca-2.md) e [`conferencia-banca-3.md`](docs/evidencias/F4/conferencia-banca-3.md)

## Rodar o protótipo completo

Pré-requisitos: Python 3.12, Docker e uma chave da OpenAI (embeddings e respostas do chat, classificação e minutas). No Windows, use o WSL2 ([`docs/00`](docs/00-LEIA-PRIMEIRO.md)).

```bash
# 1) ambiente e dependências
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # preencha OPENAI_API_KEY, JWT_SEGREDO e DATABASE_URL (valor local abaixo)

# 2) banco, migrações e dados
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db
python scripts/migrate.py                       # lê o DATABASE_URL do .env
set -a && source .env && set +a                 # os dois scripts abaixo leem só do ambiente
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-17 --carregar   # dados FICTÍCIOS reprodutíveis (seed 43)
python scripts/ingerir_acervo.py                                                   # grava os lotes de data/acervo/gemini/ no banco (carga e quarentena); 3 a 5 min
python scripts/preparar_demo.py --autorizar-acervo                                 # contas FICTÍCIAS já ativas (pede a senha), acervo autorizado e números do painel

# 3) API e web (dois terminais)
uvicorn seplag_ia.api.main:app --reload --env-file .env           # http://localhost:8000/health
API_URL=http://localhost:8000 streamlit run web/Inicio.py         # http://localhost:8501
```

- **Acervo com pendências é o esperado:** o `ingerir_acervo.py` baixa os documentos oficiais (precisa de internet) e termina com o status `concluida_com_pendencias` e **código de saída 1**, depois de cerca de 30 avisos `quarentena` no log: são os trechos do Gemini que não foram achados no documento oficial e ficam fora das respostas (lista em [`docs/dados/lacunas-acervo.md`](docs/dados/lacunas-acervo.md)). Siga para o próximo comando.
- **`.env` local:** `DATABASE_URL=postgresql+psycopg://seplag:seplag@127.0.0.1:5432/seplag` (credenciais só de desenvolvimento do `infra/docker-compose.yml`). Use `127.0.0.1`, não `localhost`: no Windows, `localhost` atrasa cada conexão em cerca de 2 s, e as telas passam do tempo de espera (#247). Defina também o `JWT_SEGREDO`: sem ele, a chave HMAC muda a cada reinício da API e as contas gravadas no Postgres deixam de ser encontradas. Escreva valores sem espaços (ou entre aspas simples), porque o `source .env` executa o arquivo no shell.
- **Contas da demo:** o protótipo não envia e-mail, então a conta criada pela web fica `pendente` e não entra. Use as do `preparar_demo.py`, que só roda em `desenvolvimento` (o padrão), com banco local e o mesmo `JWT_SEGREDO` da API. A senha segue a regra do cadastro (8 caracteres ou mais, com letra maiúscula, número e caractere especial) e vale para as três. Para não digitar, defina `SENHA_DEMO` no ambiente. Rodar de novo não duplica contas; com outra senha, troca a senha das três. O script também atualiza os números do dashboard: rode de novo para o painel mostrar o que foi criado depois.

  | Login | Papéis | Uso na demo |
  |---|---|---|
  | `cidadao.demo@exemplo.invalid` | solicitante | chat, solicitação e anexo |
  | `equipe.demo@exemplo.invalid` | atendente, revisor e gestor | fila, edição da minuta, dashboard e relatório gerencial |
  | `aprovacao.demo@exemplo.invalid` | revisor e gestor | aprovação: quem edita a minuta não pode aprová-la (RN10) |

- **Autorizar o acervo:** com `--autorizar-acervo`, quem roda o comando autoriza em lote, pela conta `equipe.demo`, os documentos do banco que têm versão ativa, não estão revogados e têm todos os trechos citados conferidos (129 de 160 em 15/12/2026). Rode depois do `ingerir_acervo.py`. **Se rodar o `ingerir_acervo.py` de novo, rode de novo o `preparar_demo.py --autorizar-acervo` e reinicie a API:** cerca de 20 documentos são PDFs que o portal oficial gera na hora, então cada download vira uma versão nova, que perde a autorização, e o índice do chat é montado quando a API liga. Sem isso, o chat responde "não encontrei" nas perguntas desses documentos (o passo 2 do roteiro, por exemplo). Sem a opção, nenhum documento é autorizado, e a cobertura do acervo no relatório gerencial fica em 0%. Com ela, vai a 100%, que quer dizer "cada serviço tem 3 ou mais documentos em vigor autorizados", e não que o chat responde tudo. A conta ganha o papel `curador_acervo`, e o menu passa a mostrar a página "Acervo", ainda em construção (#78).
- **Acervo no chat:** com `DATABASE_URL`, a API grava o índice do acervo no Postgres (`rag.chunk`, pgvector + texto em português, #282) a partir dos trechos de `data/acervo/gemini/`, e o chat só usa os documentos que a curadoria autorizou no banco (`silver.documento.autorizado`, lido na hora de cada pergunta pela view `rag.chunk_ativo`). Por isso rode antes o `ingerir_acervo.py` e, na demonstração, o `preparar_demo.py --autorizar-acervo`: documento fora do banco, sem versão ativa ou não autorizado não aparece no chat. Sem `DATABASE_URL`, o índice fica em memória e todos os documentos do Gemini valem como autorizados.
- **Primeira pergunta do chat:** ao ligar, a API confere o índice em segundo plano (#244). Na primeira vez, ela gera os embeddings do acervo, o que leva cerca de um minuto; com banco, eles ficam em `rag.embedding_cache` e, nos próximos inícios, a conferência leva menos de um segundo e não paga nada. Sem banco, ela paga e espera de novo a cada início. Antes de apresentar, ligue a API sem `--reload` (ele reinicia a API quando um arquivo muda) e faça uma pergunta de aquecimento.
- **Só a interface, sem banco e sem chave:** `MOCK=1 MOCK_ENTRAR_COMO=cidadao streamlit run web/Inicio.py` (ou `analista`, `gestor`). As telas usam os dados fictícios de `web/mock/`; detalhes em [`web/README.md`](web/README.md).
- **Avaliação do RAG:** `python scripts/avaliar.py` (sem custo; `--real` usa a OpenAI) com o gabarito completo de `tests/eval/` (91 perguntas; `--gabarito reduzido` usa as 20 perguntas da calibração do prompt). Resultados em [`docs/evidencias/avaliacao/`](docs/evidencias/avaliacao/).
- Sem `DATABASE_URL`, em `desenvolvimento` a API guarda contas e solicitações em memória, e elas se perdem quando ela reinicia.

## Desenvolvimento local (Linux e Windows/WSL2)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install          # ganchos de lint e segredos a cada commit (só num clone do Git, não na cópia do .zip)
cp .env.example .env        # variáveis em "Rodar o protótipo completo"
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db   # Postgres 16 + pgvector (só em 127.0.0.1)
python scripts/migrate.py                              # aplica db/migrations (idempotente)
pytest -q && ruff check .
```

Banco e migrações:

```bash
python scripts/migrate.py --status     # aplicadas e pendentes
python scripts/migrate.py --dry-run    # lista o que seria aplicado
docker compose -f infra/docker-compose.yml down        # para o banco (mantém os dados)
docker compose -f infra/docker-compose.yml down -v     # para e APAGA os dados locais
```

Problema comum: **porta 5432 já ocupada** (PostgreSQL instalado no sistema, por exemplo). Suba o container em outra porta e aponte o `DATABASE_URL` para ela:

```bash
# 1) defina POSTGRES_PORTA_HOST=5433 no seu .env e use --env-file (recomendado):
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db
# 2) ou, sem .env, exporte/prefixe a variável no shell:
POSTGRES_PORTA_HOST=5433 docker compose -f infra/docker-compose.yml up -d --wait db
export DATABASE_URL=postgresql+psycopg://seplag:seplag@127.0.0.1:5433/seplag
python scripts/migrate.py
```

**Atenção:** com `-f infra/docker-compose.yml` o compose lê as variáveis de `infra/.env`, **não** do `.env` da raiz. Por isso o comando usa `--env-file .env` (a variável do shell tem precedência sobre o arquivo; sem nenhuma das duas vale 5432). Os comandos `ps`, `down` e `logs` do mesmo projeto também aceitam `--env-file .env`.

`POSTGRES_PORTA_HOST` é lida pelo compose (padrão 5432). As migrações são arquivos `db/migrations/V<AAAAMMDDHHMM>__<squad>_<descricao>.sql`; nunca edite uma já aplicada (o script acusa checksum alterado), crie outra.

Regras das migrações (o `migrate.py` valida): squad `nucleo|dados|ia|experiencia`, data válida na versão, extensão `.sql` minúscula; cada arquivo roda **numa transação**, então **não use `BEGIN`/`COMMIT`/`ROLLBACK`/`START TRANSACTION`** (o arquivo é rejeitado) **nem `CREATE INDEX CONCURRENTLY`** e outros comandos que não rodam em transação (limitação: transação escondida dentro de `$$ ... $$` não é detectada pelo script, mas o Postgres a recusa). `--dry-run` e `--status` não criam a tabela de controle. Sem `DATABASE_URL` válida, o script sai com 2; erros do banco saem com 1 e log JSON, sem a senha. **Caracteres especiais na senha precisam de percent-encoding** (`@` → `%40`, `/` → `%2F`, `?` → `%3F`, `#` → `%23`); URL ambígua é recusada com exit 2 antes de conectar, sem repassar nenhum trecho dela. Timeouts inválidos também saem com 2. Limitação: `END;` (sinônimo de `COMMIT`) não é detectado. `MIGRATE_CONNECT_TIMEOUT` (padrão 30 s) e `MIGRATE_LOCK_TIMEOUT`/`--lock-timeout` (padrão 60 s) são ajustáveis.

**Produção (Neon, fora do escopo pelo ADR-009):** migre sempre com a URL **direta** (sem `-pooler` no host). O lock consultivo é de sessão e o PgBouncer em modo transação pode deixá-lo preso; o script emite um aviso se detectar `-pooler`.

## API (FastAPI)
```bash
uvicorn seplag_ia.api.main:app --reload --env-file .env   # http://localhost:8000
curl -i http://localhost:8000/health                       # 200 {"status":"ok","versao":...}
curl -i -H "X-Correlation-ID: 0b8f3c2e-5d1a-4c6b-9e7f-112233445566" http://localhost:8000/health
```
- Variáveis: `AMBIENTE` (`desenvolvimento`, `teste`, `preview`, `producao`; em produção `/docs` fica desligado), `WEB_ORIGEM` (origens do CORS separadas por vírgula; padrão `http://localhost:8501`; `*` é recusado) e `NIVEL_LOG` (padrão `INFO`). O código não carrega `.env` sozinho: use `--env-file`.
- Erros sempre em `application/problem+json` (RFC 7807) com `correlation_id`; o cabeçalho `X-Correlation-ID` (UUID) é aceito e devolvido em toda resposta. Logs em JSON, com CPF, e-mail e telefone mascarados.

### Autenticação (`/v1/auth`, issue #26)
- Rotas: `POST /cadastro` (202), `POST /confirmar-email` (204), `POST /codigo/reenvio` (sempre 202; 429 antes de 60 s), `POST /login` (200, `etapa: "concluido"`; o 2FA da #36 ficou fora do MVP), `POST /refresh` (200), `POST /logout` (204) e `GET /eu` (200). Status e corpos seguem `contracts/openapi.yaml`.
- `JWT_SEGREDO`: chave HS256 com no mínimo 32 bytes. Ela é **obrigatória** em `preview` e `producao`: `resolver_chave_jwt` falha sem ela ao montar o serviço de autenticação. Em `desenvolvimento` e `teste`, se faltar, a API usa uma chave temporária e avisa no log; os tokens deixam de valer quando a API reinicia. Para gerar uma chave: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- TTLs fixos da RNF-SEG-04: o access token (JWT) vale 15 min (`expires_in: 900`) e o refresh, que é opaco e de uso único, vale 7 dias (`refresh_expires_in: 604800`). Reusar um refresh já usado revoga a sessão inteira, e o logout revoga a sessão do claim `sid`.
- Conta ainda não confirmada: um novo cadastro com o mesmo e-mail só reenvia o código. A senha nunca muda por um pedido sem autenticação, e quem esqueceu a senha antes de confirmar usa a recuperação (RF15). Durante o bloqueio por tentativas erradas, nem a senha certa entra, nem quando chega no meio de uma rajada.
- Senha (RNF-SEG-01): pelo menos 8 caracteres, com letra maiúscula, número e caractere especial. O hash usa scrypt com n=2¹⁴, r=8, p=1 e salt de 16 bytes (RNF-SEG-02).
- **Persistência:** com `DATABASE_URL`, contas, sessões e refresh tokens ficam no Postgres (`autenticacao_postgres.py`, #164), com CPF e e-mail buscados por HMAC-SHA256 (chave derivada do `JWT_SEGREDO`). **Atenção:** hoje eles são gravados com o `CifradorDeTeste`, um embaralhamento reversível que **não é criptografia**; a cifragem real é a #37. Sem ela, em `desenvolvimento` e `teste`, ficam em memória.
- **Limitação:** o protótipo não envia e-mail. O notificador de console registra apenas "código enviado", sem o código e sem o e-mail, e o 2FA ficou fora do MVP. Para entrar com a API real, crie as contas com `python scripts/preparar_demo.py`. Para ver o fluxo do código, rode os testes (`pytest tests/unit/test_api_auth.py`) ou use a web com `MOCK=1`.
- **Só em `desenvolvimento` e `teste`:** em `preview` e `producao`, se a autenticação estiver com o repositório em memória ou com o notificador de console, a API **sobe normalmente** (o `/health` segue no ar), mas `/v1/auth/*` e as rotas protegidas respondem **503** `servico-indisponivel` ("Autenticação indisponível: persistência não configurada."), e a inicialização registra o erro `autenticacao_indisponivel` no log. Mesmo com `DATABASE_URL`, `preview` e `producao` respondem 503 enquanto o notificador for o de console (sem SMTP, RF21) e o cifrador for o de teste (#37). Por isso a entrega roda em `desenvolvimento`.
- **Orientação para a web: serialize o refresh.** Dois `POST /v1/auth/refresh` com o mesmo token ao mesmo tempo contam como reuso (detecção de roubo) e **revogam a sessão**. A web deve fazer um refresh por vez, por exemplo com uma trava em `st.session_state`, e reaproveitar o resultado nas outras chamadas que receberam 401. O `refresh_token` tem no máximo 128 caracteres.

### Autorização (RBAC, issue #27)
Toda rota protegida declara a permissão do `x-permissao` da operação no contrato com `exige(...)` (`seplag_ia.api.permissoes`):
```python
from typing import Annotated
from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.permissoes import exige
from seplag_ia.dominio.permissoes import Permissao


@router.post("/{protocolo}/decisoes", operation_id="revisao_decidir")
def revisao_decidir(usuario: Annotated[UsuarioAutenticado, exige(Permissao.MINUTA_APROVAR)]): ...


@router.get("/fila", operation_id="revisao_listar_fila", dependencies=[exige(Permissao.FILA_VER)])
def revisao_listar_fila(): ...
```
- Respostas: 503 `servico-indisponivel` (autenticação desligada), 401 `nao-autenticado` (sem token ou sessão inválida), 403 `aceite-pendente` (termos sem aceite) e 403 `sem-permissao` com a extensão `permissao` (nada além disso). O 403 não revela papéis nem dados do usuário.
- `exige(a, b)` exige as duas; `exige(a, b, modo="alguma")` basta uma. `exigir_aceites=False` só nas operações `titular_*` e `catalogo_*`. `publico` e `cron` são recusados na montagem: rota pública não usa `exige` e os jobs usam o `CRON_SECRET`.
- As permissões vêm dos papéis **atuais** do usuário (não dos papéis gravados no token), então retirar um papel vale na próxima requisição. A matriz do §5 fica numa única fonte no código, `dominio/permissoes.py::PERMISSOES_POR_PAPEL`, e um teste compara essa matriz com o §5, com o contrato e com a seed de `app.papel_permissao` (PR #86).
- `exige` confere só o papel. A posse (`conta:propria`, `chat:usar`, `solicitacao:propria`) é verificada no domínio, que responde 404 a quem não é dono. Regras extras, como a segregação de funções (RN10), também ficam no domínio.
- O teste `tests/unit/test_api_conformidade_rbac.py` percorre as rotas `/v1/*` e falha se alguma operação protegida do contrato não tiver `exige` com exatamente o seu `x-permissao`. As rotas `auth_*` usam `usuario_atual` direto.

## Qualidade e cobertura
```bash
ruff check . && ruff format --check .
pytest -q --cov                                   # falha se a cobertura ficar abaixo de 80%; leva de 8 a 15 min, quase sem saída na tela
coverage report --fail-under=80 --skip-empty      # mesmo piso, como no passo do CI
```
O piso de 80% vale para `dominio/`, `core/` e `ia/` (exceto `ia/prompts/`), conforme o `source`/`omit` do `pyproject.toml` (RNF-QUA-02). Detalhes em [`docs/evidencias/F1/22-cobertura.md`](docs/evidencias/F1/22-cobertura.md).

Atenção ao rodar testes parciais:
- O piso vale para a suíte completa. Numa execução parcial com `--cov`, use `--cov-fail-under=0` (ou `--no-cov`), senão ela falha por cobertura baixa.
- Armadilha: em `pytest --cov tests/x.py` o caminho vira argumento do `--cov`. Escreva `pytest --cov --cov-fail-under=0 tests/x.py`.

## Equipe e créditos

| Integrante | Squad | Responsabilidade |
|---|---|---|
| Gabriele | Núcleo | Liderança técnica, API, domínio, segurança e DevOps |
| Leandro | Dados | Banco, camadas do acervo, KPIs, governança e LGPD de dados |
| Adriano | IA | RAG, agente, extração de documentos, prompts, guardrails e avaliação |
| Maria Luiza | Experiência | Telas em Streamlit, UX, acessibilidade |

**Ferramentas de apoio ao desenvolvimento:** o código, os testes e a documentação foram produzidos pela equipe com o auxílio do **Claude Code** (Anthropic), usado como assistente de programação, sob revisão e decisão humanas, e do **Gemini** (Google), usado na pesquisa das fontes oficiais que formam o acervo (`data/acervo/gemini/`). O uso de ferramentas de engenharia fora do produto foi liberado pelo professor ([`docs/perguntas-professor.md`](docs/perguntas-professor.md)). Nenhuma das duas faz parte do sistema entregue, que usa a API da OpenAI.
