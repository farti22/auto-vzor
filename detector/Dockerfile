# syntax=docker/dockerfile:1
# CPU по умолчанию
ARG BASE_IMAGE=python:3.13-slim
FROM ${BASE_IMAGE}

ARG EXTRA_PACKAGES=""
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libglib2.0-0 libgl1 ca-certificates ${EXTRA_PACKAGES} \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY detector/requirements.txt .
RUN --mount=type=cache,id=pip,target=/root/.cache/pip \
    pip3 install torch torchvision --index-url ${TORCH_INDEX} && \
    pip3 install -r requirements.txt
COPY contracts ./contracts
COPY detector/ .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
