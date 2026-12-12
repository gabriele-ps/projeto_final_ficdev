# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · Versionamento: SemVer.

## [Não lançado]
### Adicionado
- Bootstrap do projeto: requisitos, arquitetura e fluxogramas, regras de Git, equipes de agentes do Claude Code, prompt de pesquisa de fontes (Gemini) com JSON Schema, CI, Docker Compose do banco e notificações por WhatsApp.
- Estrutura `src/seplag_ia/` (api, core, dominio, ia, dados, notificacoes), pre-commit com ruff e verificador de segredos, cobertura configurada (piso de 80% a ativar na F1) e badge do CI no README (#6).
- Testes de estrutura de pacotes, do verificador de segredos e do workflow de CI; matriz de testes (`docs/testes/matriz.md`) e evidências da #6 (`docs/evidencias/F0/`) (#6).
- Contrato da API v1 (`contracts/openapi.yaml`, OpenAPI 3.1): auth com 2FA, conversas, mensagens com streaming, solicitações, anexos, revisão, dashboard, relatório gerencial, admin, LGPD, notificações e jobs, com permissão por operação (`x-permissao`) e erros RFC 7807; ADRs 001–004 revisados e limites de hospedagem conferidos (#8).
