# syntax=docker/dockerfile:1
# CPU по умолчанию
ARG BASE_IMAGE=python:3.15-slim
FROM ${BASE_IMAGE}
COPY --from=ghcr.io/astral-sh/uv:0.9.13 /uv /usr/local/bin/uv

ARG EXTRA_PACKAGES=""
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu

RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    ffmpeg libglib2.0-0 libgl1 ca-certificates zlib1g ${EXTRA_PACKAGES}
WORKDIR /app
COPY detector/requirements.txt .
# uv из ghcr, torch со своего индекса, общий кэш между сборками.
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv pip install --system --no-python-downloads torch torchvision --index-url ${TORCH_INDEX} \
    && uv pip install --system --no-python-downloads -r requirements.txt \
    && rm -f /usr/local/bin/uv

RUN pip install --no-cache-dir lap==0.5.14
COPY contracts ./contracts
COPY detector/ .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
