# syntax=docker/dockerfile:1
FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY detector/requirements.txt .
RUN --mount=type=cache,id=pip,target=/root/.cache/pip \
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu && \
    pip install -r requirements.txt
COPY contracts ./contracts
COPY detector/ .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
