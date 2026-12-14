#!/usr/bin/env bash
# Copia os comandos do time (.claude/commands/*.md) para os prompts personalizados do Codex.
# Uso: bash scripts/codex_instalar_prompts.sh   (rode de novo sempre que os comandos mudarem)
set -euo pipefail
raiz="$(cd "$(dirname "$0")/.." && pwd)"
destino="${CODEX_HOME:-$HOME/.codex}/prompts"
mkdir -p "$destino"
for arquivo in "$raiz"/.claude/commands/*.md; do
  cp "$arquivo" "$destino/$(basename "$arquivo")"
  echo "instalado: $(basename "$arquivo" .md)"
done
echo "Prompts em $destino. No Codex, digite / e procure pelo nome (ex.: retomar)."
