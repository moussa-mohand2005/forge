FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN python -m pip install --no-cache-dir pytest==9.0.2 pytest-cov==7.0.0 fastapi==0.124.0 httpx==0.28.1
WORKDIR /workspace
USER 65534:65534

