#!/usr/bin/env bash
# Grava no infra/producao/.env do servidor a chave da OpenAI e a senha de entrada do site.
# Pede os dois sem mostrar o que é digitado; a senha só é guardada como hash bcrypt (Caddy).
# Uso (no servidor, como root): /opt/seplag-ia/infra/producao/configurar-segredos.sh
set -euo pipefail
cd "$(dirname "$0")"
test -f .env || { echo "Falta o .env: copie o env.exemplo (cp env.exemplo .env) e preencha o resto."; exit 1; }

read -rsp "Cole a chave da OpenAI e aperte Enter (não aparece nada na tela): " CHAVE; echo
read -rsp "Escolha a senha de entrada do site: " SENHA; echo
read -rsp "Repita a senha: " SENHA2; echo
[ -n "$CHAVE" ] || { echo "Chave vazia: nada foi gravado."; exit 1; }
[ "$SENHA" = "$SENHA2" ] || { echo "As senhas são diferentes: nada foi gravado."; exit 1; }
[ ${#SENHA} -ge 8 ] || { echo "Use uma senha com 8 caracteres ou mais: nada foi gravado."; exit 1; }

HASH=$(docker run --rm caddy:2 caddy hash-password --plaintext "$SENHA")
CHAVE="$CHAVE" HASH="$HASH" python3 - <<'PY'
import os, pathlib, re
arquivo = pathlib.Path(".env")
texto = arquivo.read_text()
for nome, valor in (("OPENAI_API_KEY", os.environ["CHAVE"]), ("SENHA_SITE_HASH", "'" + os.environ["HASH"] + "'")):
    linha = f"{nome}={valor}"
    if re.search(rf"^{nome}=", texto, flags=re.M):
        texto = re.sub(rf"^{nome}=.*$", lambda _: linha, texto, flags=re.M)
    else:
        texto += f"\n{linha}\n"
arquivo.write_text(texto)
PY
chmod 600 .env
echo "Pronto: a chave da OpenAI e a senha do site foram gravadas no .env."
