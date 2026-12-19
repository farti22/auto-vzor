# syntax=docker/dockerfile:1
FROM python:3.15-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /usr/local/bin/uv
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends zlib1g
WORKDIR /app
COPY analyzer/requirements.txt .
# uv из ghcr, пакеты через uv + кэш BuildKit. pip/uv в runtime не нужны.
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv pip install --system --no-python-downloads -r requirements.txt \
    && rm -rf /usr/local/lib/python3.15/site-packages/pip \
              /usr/local/lib/python3.15/site-packages/pip-*.dist-info \
              /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.15 \
              /usr/local/lib/python3.15/ensurepip/_bundled \
              /usr/local/bin/uv
COPY contracts ./contracts
COPY analyzer/ .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
