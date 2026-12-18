# Imagem única da API e da web para o servidor da demonstração (KVM 2). Guia: docs/hospedagem-kvm2.md.
# Contexto do build: a raiz do repositório (ver docker-compose.yml). O .dockerignore da raiz deixa
# de fora .env, .venv, .git e testes.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependências primeiro, para o cache do Docker não reinstalar tudo a cada mudança de código.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e ".[web]"

# Editável (-e): o código acha data/acervo/gemini pela posição das pastas (parents[4] = /app).
COPY . .

RUN useradd --create-home --uid 1000 app && chown -R app:app /app
USER app
