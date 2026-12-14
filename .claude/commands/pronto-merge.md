---
description: Confere sozinho se o seu PR pode entrar e marca com o label pronto-merge (sem precisar avisar a Gabriele pelo WhatsApp)
---
Use quando corrigir os pontos de uma revisão ou quando um PR anterior da sua fila for mesclado. Argumento: o número do PR. Sem argumento, use o PR da branch atual.

1. `git fetch origin && git merge origin/develop` na branch do PR. Se der conflito:
   - resolva sem `--force`;
   - nas migrações já mescladas, fique com a versão da develop;
   - em CHANGELOG e matriz, mantenha as duas partes.
2. Rode e confira que tudo passa:
   - `ruff check .`
   - `ruff format --check .` (se falhar, rode `ruff format .` e faça commit)
   - `pytest -q`
   - `python scripts/validar_contratos.py`
3. `git push`. Espere o CI: `gh pr checks <N> --watch`. Se falhar, corrija e volte ao passo 2.
4. Se a revisão anterior pediu mudanças, comente no PR **uma linha por bloqueador**, no formato "item → commit `<sha>`", como resposta.
5. **Só se tudo acima estiver ok:** `gh pr edit <N> --add-label pronto-merge`. Se a API recusar, use `gh api repos/{owner}/{repo}/issues/<N>/labels -f "labels[]=pronto-merge"`.
6. **Pilha:** se o PR estiver empilhado e o anterior ainda não tiver entrado, não marque. Espere o merge do anterior e repita a partir do passo 1.

Não é preciso avisar ninguém pelo WhatsApp. A Gabriele acompanha o label e manda o merge.
Se você mudar algo depois de marcar, tire o label (`gh pr edit <N> --remove-label pronto-merge`) e repita.
