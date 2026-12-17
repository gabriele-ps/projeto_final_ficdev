# Conferência da banca 3: versão `v1.0.3`, instalação do zero e auditoria do pacote

**Data:** 17/12/2026, das 11h50 às 12h40 (horário de Cuiabá). **Código avaliado:** o `.zip` da tag `v1.0.3` baixado do GitHub (`archive/refs/tags/v1.0.3.zip`), descompactado numa pasta nova, sem `.git`, sem reaproveitar ambiente virtual, clone ou banco anteriores. Banco novo num projeto do Compose separado.
**Método:** (A) fazer o papel da banca: seguir só o `docs/00-LEIA-PRIMEIRO.md` e o `README.md`, rodar as suítes, o roteiro da demonstração pela API e pelas telas, os 8 arquivos de `data/exemplos/` e os testes fora do roteiro da 2ª conferência ([`conferencia-banca-2.md`](conferencia-banca-2.md)); (B) auditar o conteúdo do `.zip` contra dados pessoais e internos da equipe: anotações de processo, rastros de ferramentas de apoio, nomes, e-mails, telefones, CPFs, caminhos de máquina, segredos e metadados de arquivos binários.

Esta matriz não reproduz nenhum dado encontrado: cita só o arquivo e o tipo.

## 1. Instalação do zero (parte A)

| Passo | Resultado | Tempo |
|---|---|---|
| Baixar e descompactar o `.zip` | ✅ 597 arquivos, os mesmos da tag | 3 s |
| `python3 -m venv .venv` e `pip install -e ".[dev]"` | ✅ Python 3.12.3 | 1 min 44 s |
| `docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db` (porta 5435) | ✅ volta com o banco saudável | 7 s |
| `python scripts/migrate.py` logo em seguida | ✅ de primeira: 22 migrações | 2 s |
| `ruff check .` e `ruff format --check .` | ✅ | < 5 s |
| `pytest -q --cov` (sem banco) | ✅ 4.506 aprovados, 621 ignorados, cobertura 92,44% | 14 min |
| `pytest tests/integration` (banco descartável) | ✅ 690 aprovados | 4 min 52 s |
| `gerar_dados_ficticios.py --data-referencia 2026-12-17 --carregar` | ✅ | 6 s |
| `ingerir_acervo.py` | ✅ `concluida_com_pendencias`, código 1 e 31 trechos em quarentena, como o README avisa | 4 min 33 s |
| `preparar_demo.py --autorizar-acervo` | ✅ 3 contas; 128 documentos autorizados (4 revogados, 9 sem versão ativa, 19 com trecho não conferido) | 6 s |
| API sem `--reload` e primeira pergunta | ✅ `/health` 200; a primeira pergunta respondeu em 64 s (índice montado) | 65 s |

## 2. Roteiro e testes fora do roteiro (parte A)

| Item | Resultado |
|---|---|
| Passos 1 a 4 (chat) | ✅ citações de `SEP04-DOC-002`, `SEP07-DOC-009` e `SEP10-DOC-010`; "não encontrei" no Disque-Servidor; identidade; injeção e fora do escopo bloqueados; dado de terceiro recusado |
| Passos 5 e 6 (PDF e áudio, SEP07) | ✅ `aguardando_revisao` em 9 s; o cidadão não vê a minuta; o áudio dá o mês de referência e **não** gera `matricula_divergente` |
| 8 arquivos de exemplo num pedido SEP09 | ✅ os 8 anexos extraídos com a origem; alertas `linhas_duplicadas` e `valores_ausentes` |
| RF03: JSON com matrícula diferente da do formulário | ✅ alerta `matricula_divergente` e verificação `RN02:matricula_coerente` = `nao_atende` |
| Passo 7 (revisão e entrega) | ✅ versão 2 salva; RN10 com 403; aprovação por outra conta; o cidadão vê "Respondida" com fontes e o aviso de aprovação humana; edição depois de publicada → 409 |
| Passos 8 e 9 (dashboard e relatório) | ✅ 8 indicadores com base, G1–G6 e T1–T6 com CSV; filtros combinados; T6 com 57 linhas e títulos oficiais (nenhuma "fora do acervo"); relatório gerado, editado, aprovado por outra conta, exportado, reprovado, regerado e devolvido para correção |
| Telas reais (AppTest, 3 contas) | ✅ todas as páginas sem exceção, com acesso negado onde deve |
| `MOCK=1` (cidadão, analista, gestor) | ✅ 13 páginas sem exceção em cada perfil |
| Acesso indevido, anexos inválidos, idempotência, injeção | ✅ 403/404/401/413/422/409 como na 2ª conferência. SEP06 sem matrícula é aceito e vira pendência `CAMPO_AUSENTE` (RN02), como esperado |
| Queda da API com `kill -9` | ❌ **A1**: ver §4 |

## 3. Auditoria do pacote (parte B)

| Verificação | Resultado |
|---|---|
| Arquivos de ferramentas de apoio (`.claude/`, `CLAUDE.md`, `AGENTS.md`, `equipes/`) | ✅ nenhum |
| Menções à ferramenta de programação fora dos créditos e das exceções liberadas (ADR-001, `docs/01` §3, `docs/perguntas-professor.md`) | ✅ nenhuma |
| Nomes dos integrantes fora dos créditos | ✅ nenhum. Usuários do GitHub só no `CODEOWNERS`, no modelo de ADR (exceção técnica) e na URL do repositório |
| Anotações de processo (sessões, lembretes, listas pessoais, conversas) | ✅ nenhuma. "Handoff" aparece só como tipo de issue entre squads (`docs/03`) |
| Rastros de processo interno | ⚠️ **B1**: `scripts/github/backlog.json` (68 itens) e `scripts/github/criar_backlog.py` sugeriam um responsável por ferramenta de apoio em cada item. **B2**: `docs/ux/fluxos.md` (P5) citava esse responsável e um documento interno. **B3**: `CHANGELOG.md` (1.0.1) e `conferencia-banca.md` (§3) descreviam os arquivos internos removidos |
| E-mails | ✅ só fictícios (`.invalid`, `exemplo`) e institucionais públicos do acervo |
| CPFs | ⚠️ **B4**: CPFs válidos fora do padrão fictício (`999`) em cerca de 45 arquivos de teste, no exemplo do contrato (`contracts/openapi.yaml`), no modo `MOCK=1` (`web/cliente_api.py`) e na documentação da web. São números de exemplo, mas são CPFs válidos |
| Telefones, matrículas | ✅ fictícios ou institucionais do acervo |
| Caminhos de máquina, usuários do sistema, hostnames, IPs | ✅ nenhum (só IPs de documentação e de teste de SSRF) |
| Segredos (`sk-`, `OPENAI_API_KEY`, `JWT_SEGREDO`, senha das contas demo, `.env`) | ✅ nenhum; só valores de teste explícitos |
| Metadados de DOCX e XLSX | ✅ gerados por script, sem autor nem empresa, sem comentários nem revisões |
| Metadados de PDF | ✅ sem autor; os relatórios do Gemini não têm link de conversa nem conta |
| PNG, WAV | ✅ sem EXIF nem blocos de texto. Os 9 prints de `docs/evidencias/exemplos/` mostram só a aplicação, com dados fictícios, sem barra do navegador |
| `data/acervo/gemini/*` | ✅ o campo `pesquisador` traz o nome do modelo |
| Arquivos versionados indevidos e `.gitattributes` | ✅ nenhum; `export-ignore` não é necessário |

## 4. Defeito encontrado

**A1 — retomada não cobria `recebida`.** Uma solicitação foi criada e a API foi derrubada com `kill -9` cerca de 1 s depois, quando ela ainda estava em `recebida` com a trava do processamento já pega. Ao religar, a retomada listou 0 solicitações, porque só buscava `em_processamento`. Depois de 7 min a solicitação continuava em `recebida`: o cidadão veria "Em análise" para sempre, e a mesa não a destrava ("Tentar de novo" vale para `em_correcao` e `erro_processamento`).

## 5. Correções (`v1.0.4`, #312)

| Achado | Correção |
|---|---|
| A1 | A retomada passa a listar `recebida` e `em_processamento` (`dominio/processamento_postgres.py` e `processamento_memoria.py`); testes de unidade e de integração novos |
| B1 | Campo e linha retirados do backlog e do script |
| B2 | P5 passa a citar o Squad IA e `docs/ia/` |
| B3 | Texto genérico ("arquivos de configuração das ferramentas de apoio ao desenvolvimento") |
| B4 | Os CPFs válidos passam a começar com `999`, com novos dígitos verificadores; o exemplo do contrato vira `999.230.123-60` |

As linhas das seções 1 a 3 ficam como estavam na `v1.0.3`, para registrar o que foi encontrado. A instalação do zero do `.zip` da `v1.0.4` fica registrada na issue #312.
