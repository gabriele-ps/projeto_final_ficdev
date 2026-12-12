# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) · Versionamento: SemVer.

## [Não lançado]
### Adicionado
- Bootstrap do projeto: requisitos, arquitetura e fluxogramas, regras de Git, equipes de agentes do Claude Code, prompt de pesquisa de fontes (Gemini) com JSON Schema, CI, Docker Compose do banco e notificações por WhatsApp.
- `scripts/migrate.py` (migrações com tabela de controle, checksum, lock e `--status`/`--dry-run`), migração das extensões e porta do banco configurável no Compose (`POSTGRES_PORTA_HOST`) (#7).
