# syntax=docker/dockerfile:1
FROM python:3.13-slim
WORKDIR /app
COPY analyzer/requirements.txt .
RUN --mount=type=cache,id=pip,target=/root/.cache/pip \
    pip install -r requirements.txt
COPY contracts ./contracts
COPY analyzer/app.py .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
