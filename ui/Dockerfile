# syntax=docker/dockerfile:1
FROM python:3.13-slim
WORKDIR /app
COPY ui/requirements.txt .
RUN --mount=type=cache,id=pip,target=/root/.cache/pip \
    pip install -r requirements.txt
COPY ui/app.py .
CMD ["streamlit", "run", "app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
