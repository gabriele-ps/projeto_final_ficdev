# ADR-009: Entrega com execução local, sem hospedagem

**Status:** aceito (15/12/2026). Substitui o ADR-002.
**Decisão:** liderança técnica (Squad Núcleo)
**Issue:** #10 (fechada como fora do escopo)

## Contexto
O ADR-002 dividia a hospedagem entre Vercel (API), Streamlit Community Cloud (web) e Neon (Postgres). A divisão ainda esperava a confirmação do professor (`docs/perguntas-professor.md`, item 3), e o deploy nunca foi feito.

O PDF do projeto não pede hospedagem. Ele pede um "mínimo produto viável e **reproduzível**" (Produto esperado), "configuração reproduzível" (§10) e "README com instalação e execução" (§11). Não há menção a deploy, URL pública ou nuvem.

## Decisão
- A entrega roda **localmente**: Postgres + pgvector no `docker compose` (`infra/docker-compose.yml`), API em `:8000` e web em `:8501`, seguindo o README.
- A demonstração é feita numa máquina da equipe.
- A hospedagem (Vercel, Neon, Streamlit Cloud) sai do escopo. A pergunta 3 ao professor deixa de ser necessária.
- O código de compatibilidade com a Vercel que já existe (`api/index.py`, `vercel.json` e a derivação de `AMBIENTE` a partir do `VERCEL_ENV`) **fica** no repositório, sem uso. Ele não atrapalha a execução local e permite um deploy futuro. As restrições do ADR-002 que já viraram código (upload de até 4 MB, arquivos em `bytea`, etapas idempotentes, job diário) continuam valendo, porque também servem à execução local.

## Consequências
- Não vamos gastar tempo com o deploy antes do prazo de 17/12.
- O relatório técnico deve informar a limitação: o protótipo não tem endereço público, e o envio real de e-mail fica fora do escopo (#229).
- Se o projeto continuar depois da entrega, o ADR-002 serve de ponto de partida para o deploy.
