FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /workspace
COPY requirements.txt /tmp/intersophia-requirements.txt
RUN python -m pip install --no-cache-dir -r /tmp/intersophia-requirements.txt
