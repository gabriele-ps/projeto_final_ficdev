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
- Migrações base do banco: 8 schemas, tabelas operacionais e de auditoria comentadas, protocolo sequencial por ano, transições de situação conferidas por trigger, auditoria append-only com cadeia de hash e permissões iniciais por papel. Guia em `docs/dados/modelo-operacional.md` (#11, #81).
- Pipeline do acervo (`scripts/ingerir_acervo.py`): baixa os documentos dos lotes, guarda o original com SHA-256, extrai o texto por página, confere os trechos citados e manda para a quarentena o que falhar. Documento novo entra sem autorização; só o curador libera. Guia em `docs/dados/acervo.md` (#42).
- `scripts/validar_acervo.py`: valida os lotes de `data/acervo/gemini/` contra o schema e confere IDs, referências, datas e nome do arquivo, com mensagens em português; roda no CI (#13).
