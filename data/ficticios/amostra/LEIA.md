# Amostra dos dados fictícios

Lote pequeno e completo, para ver o formato dos dados sem rodar nada. **Tudo é fictício** (marcas `[FICTÍCIO]`, CPF com início `999`, e-mails em `ficticio.invalid`, DDD `00`; ver `docs/dados/dados-ficticios.md`).

Gerado com:

```bash
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-17 --dias 30 \
  --solicitantes 10 --solicitacoes 20 --conversas 20 --saida data/ficticios/amostra
```

Os mesmos parâmetros geram arquivos idênticos (seed 43); o `manifesto.json` traz parâmetros, contagens e SHA-256 de cada arquivo.

O lote usado na demonstração (450 solicitações, 150 solicitantes, 900 conversas) é maior e por isso não vai no Git: o `README.md` o gera em `data/ficticios/` com `--carregar`, que também grava no banco local.
