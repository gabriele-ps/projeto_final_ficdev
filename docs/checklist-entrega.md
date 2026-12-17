# Checklist da entrega (PDF §11) e rastreabilidade dos requisitos

Situação na versão de entrega `v1.0.5` (17/12/2026). **OK** = entregue e conferido na instalação do zero das conferências da banca ([`evidencias/F4/conferencia-banca.md`](evidencias/F4/conferencia-banca.md), [`evidencias/F4/conferencia-banca-2.md`](evidencias/F4/conferencia-banca-2.md) e [`evidencias/F4/conferencia-banca-3.md`](evidencias/F4/conferencia-banca-3.md), as duas últimas a partir do `.zip` da tag, com a matriz item a item contra o PDF). O detalhe por critério de aceite fica em [`docs/testes/matriz.md`](testes/matriz.md).

## 1. Entregáveis do PDF §11 (docs/01 §12)

| Entregável | Onde está | Situação |
|---|---|---|
| Código-fonte e configurações sem segredos | repositório + `.env.example`; verificador de segredos no CI | OK |
| README com instalação e execução | `README.md` (roteiro completo, #197) | OK |
| Dependências | `pyproject.toml` | OK |
| Ficha de contexto e regras de negócio | `docs/01-requisitos-e-regras.md` §1 e §7, `config/dominio/` | OK |
| Dados fictícios | `scripts/gerar_dados_ficticios.py` (lote da demo, gerado em `data/ficticios/`), amostra versionada em `data/ficticios/amostra/`, um anexo de exemplo por formato em `data/exemplos/`, `docs/dados/dados-ficticios.md` | OK |
| Gabaritos de avaliação | `tests/eval/gabarito.json` (91 perguntas, usado na avaliação de entrega) e `tests/eval/gabarito_reduzido.json` (20 perguntas, usado na calibração do prompt) | OK |
| Esquemas de dados | `contracts/schemas/`, `db/migrations/`, `docs/dados/modelo-operacional.md` | OK |
| Dicionário de dados, glossário e linhagem | `docs/dados/dicionario.md` (gerado de `COMMENT ON` por `scripts/gerar_dicionario.py`), `docs/dados/glossario.md`, `docs/dados/linhagem.md`; testes `test_governanca`, `test_gerar_dicionario` | OK (#117) |
| Acervo e instruções de indexação | `data/acervo/`, `docs/dados/acervo.md`, `docs/ia/rag.md` | OK (tabela `rag.chunk`: #170; com banco, a API usa o índice no Postgres e só os documentos autorizados pela curadoria: #282, relatório técnico §4.2) |
| Arquitetura | `docs/02-arquitetura-e-fluxogramas.md`, `docs/adr/` | OK |
| Agente: quadro PEAS | resumo em `docs/02-arquitetura-e-fluxogramas.md`; `docs/ia/agente-peas.md` | OK (#64) |
| Matriz de testes e evidências | `docs/testes/matriz.md`, `docs/evidencias/`, esta página | OK |
| Exemplos de dashboard, minutas, decisões e respostas | [`docs/evidencias/exemplos/`](evidencias/exemplos/) (IA: `scripts/gerar_exemplos_ia.py`), `docs/dados/exemplos-kpis.md` | Respostas e minutas da IA: OK (#64). KPIs: OK (#137). Telas do dashboard, da revisão e das decisões: OK ([`telas-da-demo.md`](evidencias/exemplos/telas-da-demo.md), 16/12). Logs e auditoria de uma execução: OK ([`11-logs-e-auditoria.md`](evidencias/exemplos/11-logs-e-auditoria.md)) |
| Logs e relatório técnico (limitações, custos, riscos) | `docs/relatorio-tecnico.md` (#199); exemplo de log e auditoria em [`11-logs-e-auditoria.md`](evidencias/exemplos/11-logs-e-auditoria.md) | OK (custos medidos na conferência da banca, §3) |
| Avaliação do RAG | `docs/ia/avaliacao.md`, `docs/evidencias/avaliacao/` | OK (gabarito completo, real no Postgres: hit@5 0,95, fidelidade 1,00, recusa correta 0,94) |
| Tag de versão | `v1.0.5` (entrega) | OK (tag anotada na `main`, 17/12). As `v1.0.0` a `v1.0.4` continuam como marcos anteriores |
| Teste de aceitação (instalação do zero) | [`evidencias/F4/41-teste-banca.md`](evidencias/F4/41-teste-banca.md), [`evidencias/F4/conferencia-banca.md`](evidencias/F4/conferencia-banca.md) , [`evidencias/F4/conferencia-banca-2.md`](evidencias/F4/conferencia-banca-2.md) e [`evidencias/F4/conferencia-banca-3.md`](evidencias/F4/conferencia-banca-3.md) | OK (#303, #306, #309, #312) |

## 2. Requisito → implementação → evidência

| Req. | Implementação | Testes / evidência | Situação |
|---|---|---|---|
| RF01 Recepção | `dominio/solicitacoes.py`, `api/solicitacoes.py` | `test_dominio_solicitacoes`, `test_api_solicitacoes`, `test_api_solicitacoes_complementar`; [`F1/28`](evidencias/F1/28-solicitacoes.md) | OK (telas: #175) |
| RF02 Multiformato | `ia/extracao/`, `dominio/anexos.py`, `api/multipart.py` | `test_ia_extracao`, `test_dominio_anexos_adversarial`, `test_api_multipart_adversarial` | OK (anexos no chat: #193) |
| RF03 Extração e validação | `ia/extracao/`, `ia/solicitacao/`, `config/dominio/` | `test_ia_solicitacao_dicionario`, `test_ia_extracao`, `test_regras_negocio`, `test_validar_contratos` | OK (alertas de valores ausentes e de matrícula divergente: #309) |
| RF04 Persistência | `db/migrations/`, repositórios `*_postgres.py` | `test_migrate`, `test_repositorios_selecao`; isolamento por usuário: `test_api_conformidade_rbac`, [`F1/27`](evidencias/F1/27-rbac.md) | OK (RLS fora do MVP, ver relatório técnico) |
| RF05 RAG | `ia/rag/` | `test_ia_rag_busca`, `test_ia_rag_indexador`; [avaliação real](evidencias/avaliacao/2026-12-14-real-v0.2.0.md) | OK (tabela do índice: #170; prompt 0.2.0: #187) |
| RF06 Chatbot | `dominio/conversas.py`, `api/conversas.py`, `ia/agente/` | `test_dominio_conversas`, `test_api_conversas`, `test_ia_agente_chat`, `test_ia_ferramenta_andamento` | OK (guardrails: #181; telas: #175) |
| RF07 Dashboard | `db/migrations/V202612130900__dados_gold.sql` (#109), `docs/dados/gold.md` | views de KPI e snapshot com testes no #112; telas, filtros e CSV com testes no #198 | OK (views: #112; tabela T5: #111; telas: #198; rotas `/v1/dashboard`: #232) |
| RF08 Minuta gerencial | `ia/relatorio/`, `dominio/relatorios.py`, `api/relatorios.py` | `test_ia_relatorio_minuta`, `test_dominio_relatorios` | OK (snapshot real: #112) |
| RF09 Revisão humana | `dominio/revisao.py`, `api/revisao.py` | `test_dominio_revisao`, `test_api_ressalvas_revisao` | OK (fila da equipe: #176; mesa de revisão: #183; reprocessamento: #256; atribuição e diff na API fora do MVP, ver relatório técnico §4.2) |
| RF10 Dicionário e entrega | `contracts/schemas/`, `dominio/situacao_publica.py`, `dominio/maquina_estados.py` | `test_contrato_dicionario_resposta`, `test_dominio_situacao_publica`, `test_dominio_maquina_estados`; [`F1/82`](evidencias/F1/82-contrato-dicionario-resposta.md), [`F1/29`](evidencias/F1/29-maquina-estados.md) | OK |
| RF11 Agente coordenador | `ia/workflow/`, `ia/agente/`, `ia/ferramentas/`; `docs/ia/workflow.md`, `docs/ia/ferramentas.md` | `test_ia_workflow_processar`, `test_ia_ferramenta_andamento`, `test_api_workflow_fontes`; quadro PEAS: [`agente-peas.md`](ia/agente-peas.md) | OK (PEAS: #64; buscador do acervo no Workflow: #220) |
| RF12 Auditoria e falhas | `dominio/auditoria.py`, `ia/llm/` (`RegistradorPostgres`) | `test_dominio_auditoria`, `test_ia_registro_postgres`, `test_ia_llm_openai`; retentativa de `erro_processamento`: `test_dominio_revisao`, `test_revisao` | OK (retentativa pela mesa: #256; sem job diário) |
| RNF Segurança e LGPD | `dominio/autenticacao.py`, `core/privacidade.py`, `dominio/permissoes.py` | `test_seguranca_cpf_senhas`, `test_seguranca_tokens`, `test_privacidade`, `test_api_conformidade_rbac`, `test_lgpd`, `test_retencao`; [`F1/26`](evidencias/F1/26-auth.md), [`F1/27`](evidencias/F1/27-rbac.md); documentos em `docs/lgpd/` | OK (retenção e exclusão a pedido do titular: #118; retenção dos resultados de qualidade: #212) |
| RNF Qualidade | CI com ruff, pytest, cobertura e segredos; regras de qualidade de dados em `db/migrations/V202612131000__dados_qualidade.sql`, `docs/dados/qualidade.md` | [`F1/22`](evidencias/F1/22-cobertura.md), `test_ci_workflow`, `test_qualidade` | OK (regras de DQ: #111) |
| RNF Desempenho | `db/migrations/V202612131400__dados_desempenho.sql`, `scripts/medir_desempenho.py`, `docs/dados/desempenho.md` | `test_desempenho` | OK (#120) |
