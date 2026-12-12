---
description: Primeira execução nesta máquina — pergunta perfil, SO e configura WhatsApp/permissões
---
Execute a seção "Primeira execução" de `docs/00-LEIA-PRIMEIRO.md` passo a passo:

1. Use a ferramenta de perguntas (AskUserQuestion) para perguntar, em uma única rodada:
   - Quem é você? (Gabriele / Leandro / Adriano / Maria Luiza)
   - Qual sistema operacional? (Linux nativo / Windows com WSL2 / Windows sem WSL / macOS)
   - Quer avisos no WhatsApp quando eu precisar de permissão ou os tokens acabarem? (Sim / Não)
   - Quer aviso também quando eu terminar uma tarefa e ficar ocioso? (Sim / Não)
2. Mapeie a pessoa para o squad: Gabriele=nucleo, Leandro=dados, Adriano=ia, Maria Luiza=experiencia.
3. Se for Windows sem WSL: explique por que recomendamos WSL2 (Docker, scripts bash, paridade com a produção) e ofereça o roteiro de instalação da seção "Windows". Só prossiga sem WSL se a pessoa insistir, e então registre `"so": "windows"` e use comandos PowerShell equivalentes.
4. Verifique as ferramentas (`git --version`, `gh --version`, `python3 --version` (ou `python`), `docker --version`, `docker compose version`). Liste o que falta, com o comando de instalação adequado ao SO, e espere a pessoa instalar.
5. Verifique `gh auth status`. Se não estiver logada, peça para rodar `gh auth login` (HTTPS + navegador).
6. Crie `.claude/perfil.local.json` com: nome, squad, github (de `gh api user -q .login`), so, criado_em.
7. Se quiser WhatsApp: oriente a ativação do CallMeBot (seção "WhatsApp" do LEIA-PRIMEIRO) e peça para a PRÓPRIA pessoa criar `.claude/whatsapp.local.json` (você não deve ler esse arquivo; ele contém a apikey). Depois rode `python3 .claude/hooks/notificar.py teste "Configuração concluída ✅"` e pergunte se a mensagem chegou.
8. Confirme que `.env` existe (sem lê-lo: `test -f .env && echo ok`). Se não existir, peça para a pessoa copiar `.env.example` para `.env` e preencher a OPENAI_API_KEY.
9. Leia `equipes/<squad>.md` e apresente à pessoa, em até 10 linhas: o papel do squad, a equipe de agentes e as 3 primeiras issues da fase atual.
