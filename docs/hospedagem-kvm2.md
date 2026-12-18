# Hospedagem da demonstração (VPS KVM 2, Hostinger)

Decisão da Gabriele (17/12/2026): publicar a demonstração para a equipe e a banca. O ADR-009 deixava o
deploy fora do escopo, porque o PDF pede "configuração reproduzível", não hospedagem; esta é uma
publicação de **demonstração**, com dados **fictícios**.

| Item | Valor |
|---|---|
| Endereço | https://assistente-seplag-mt.tech (reserva: https://srv2287306.hstgr.cloud) |
| Servidor | Hostinger KVM 2 (2 vCPU, 8 GB, Ubuntu 24.04), Campinas |
| Entrada | o navegador pede usuário `banca` e uma senha (Caddy `basic_auth`); a senha fica com a Maria Luiza |
| Contas | `cidadao.demo`, `equipe.demo`, `aprovacao.demo` @exemplo.invalid (`preparar_demo.py`) |
| Pasta | `/opt/seplag-ia` (código) e `/opt/seplag-ia/infra/producao/.env` (segredos, só no servidor) |

## Como funciona (`infra/producao/`)

- **db**: Postgres 16 + pgvector, sem porta pública.
- **app**: API (uvicorn em `127.0.0.1:8000`) e web (Streamlit em `:8501`) no **mesmo container**. A web
  chama a API por `http://127.0.0.1:8000`, o único `http` que o `web/cliente_api.py` aceita fora de
  `https`. Se uma das duas cair, o container reinicia as duas.
- **caddy**: HTTPS automático (Let's Encrypt), senha de entrada e redirecionamento de `www.`.
- Firewall (`ufw`): só 22, 80 e 443.

**Por que `AMBIENTE=desenvolvimento`:** em `producao`, a API devolve 503 no login, no chat e nas
solicitações enquanto houver o cifrador de teste e nenhum SMTP (#298, fora do MVP). Os dados são
fictícios e a proteção fica por fora: HTTPS, senha de entrada e a API sem porta pública (o `/docs`
não sai pelo Caddy). Antes de dados reais, é preciso fechar a #298 e trocar para `producao`.

## Montar do zero

```bash
# no servidor (Ubuntu 24.04), como root
curl -fsSL https://get.docker.com | sh
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443 && ufw --force enable
git clone https://github.com/gabriele-ps/projeto_final_ficdev.git /opt/seplag-ia
cd /opt/seplag-ia/infra/producao
cp env.exemplo .env && nano .env      # DOMINIO, POSTGRES_SENHA e JWT_SEGREDO (openssl rand -hex ...)
./configurar-segredos.sh              # pede a chave da OpenAI e a senha do site, sem mostrar
docker compose up -d --build

# carga (uma vez): migrações, dados fictícios, acervo e contas da demo
R="docker compose run --rm --no-deps -e AMBIENTE=desenvolvimento app"
$R python scripts/migrate.py
$R python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-17 --carregar
$R python scripts/ingerir_acervo.py
docker compose run --rm --no-deps -e AMBIENTE=desenvolvimento -e SENHA_DEMO='...' app \
  python scripts/preparar_demo.py --autorizar-acervo
docker compose restart app            # o índice do chat é montado na partida, com o acervo já no banco
```

O domínio precisa de um registro **A** `@` com o IP do servidor (e `www` como CNAME). Enquanto ele
propaga, `DOMINIO_ALTERNATIVO` mantém o hostname do VPS funcionando.

## Operação

| Tarefa | Comando (em `/opt/seplag-ia/infra/producao`) |
|---|---|
| Ver se está tudo de pé | `docker compose ps` |
| Logs da API e da web | `docker compose logs -f app` |
| Atualizar o código | `git pull` (na raiz) e `docker compose up -d --build app` |
| Trocar a senha do site ou a chave da OpenAI | `./configurar-segredos.sh` e `docker compose up -d` |
| Reiniciar | `docker compose restart app` |
| Desligar (mantém os dados) | `docker compose down` |

Acesso SSH: chave `seplag-ia` cadastrada no painel da Hostinger. Coloque um limite de gasto na conta
da OpenAI: o chat da banca usa a chave do `.env`.
