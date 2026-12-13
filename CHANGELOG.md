# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · Versionamento: SemVer.

## [Não lançado]
### Adicionado
- Bootstrap do projeto: requisitos, arquitetura e fluxogramas, regras de Git, equipes de agentes do Claude Code, prompt de pesquisa de fontes (Gemini) com JSON Schema, CI, Docker Compose do banco e notificações por WhatsApp.
- Estrutura `src/seplag_ia/` (api, core, dominio, ia, dados, notificacoes), pre-commit com ruff e verificador de segredos, cobertura configurada (piso de 80% a ativar na F1) e badge do CI no README (#6).
- Testes de estrutura de pacotes, do verificador de segredos e do workflow de CI; matriz de testes (`docs/testes/matriz.md`) e evidências da #6 (`docs/evidencias/F0/`) (#6).
- `scripts/migrate.py` (migrações com tabela de controle, checksum, lock e `--status`/`--dry-run`), migração das extensões e porta do banco configurável no Compose (`POSTGRES_PORTA_HOST`) (#7).
- Contrato da API v1 (`contracts/openapi.yaml`, OpenAPI 3.1): auth com 2FA, conversas, mensagens com streaming, solicitações, anexos, revisão, dashboard, relatório gerencial, admin, LGPD, notificações e jobs, com permissão por operação (`x-permissao`) e erros RFC 7807, validado no CI com `openapi-spec-validator` (ADR-005 aceito). Inclui: proteção de dados pessoais (CPF completo só por `POST` com motivo e auditoria; meus dados com CPF mascarado; aceite de nova versão dos termos), eventos do chat com `tipo`, resposta publicada só com campos públicos, rotina diária por GET (Vercel Cron) e POST (manual) e fuso America/Cuiaba nas datas de negócio. ADRs 001–005 revisados, limites de hospedagem conferidos e perguntas ao professor registradas em `docs/perguntas-professor.md` (#8).
- Esqueleto da API FastAPI: `GET /health` com versão, erros RFC 7807 (`problem+json`) com `correlation_id`, cabeçalho `X-Correlation-ID`, logs JSON com PII mascarada, CORS restrito e entrada da Vercel (`api/index.py`) (#9).
- Catálogo de serviços v1 (`config/dominio/servicos.json`): SEP01–SEP10 e GERAL com nome, tag, descrição simples e tipo de atendimento, prazos marcados como simulação e JSON Schema (`contracts/schemas/servicos.v1.json`) validado no CI (#12).
- Cadastro e login com CPF (#26): validação de CPF, senha forte (RNF-SEG-01) com hash scrypt, confirmação de e-mail por código de 6 dígitos, login com erro genérico e bloqueio progressivo, access JWT de 15 min e refresh de 7 dias com rotação (reuso derruba a sessão), logout e `GET /v1/auth/eu`. Nesta etapa as contas ficam em memória (somem ao reiniciar) e o código não é enviado por e-mail; a gravação no banco vem depois da #11.
- Contrato da API 1.1.0 (label `contrato`): `refresh_token` no corpo de `POST /v1/auth/refresh` passa a aceitar no máximo 128 caracteres (`maxLength: 128`). O token emitido tem 43 caracteres, então nenhum cliente correto é afetado (#26).
- Autenticação mais resistente a requisições simultâneas (#26): tentativas de código, reenvio, falhas de login e ativação da conta agora são operações atômicas. 20 palpites ao mesmo tempo não passam do limite de 5, e um código já usado não volta a valer. Em `preview` e `producao`, a API não sobe enquanto a autenticação estiver em memória.
