FROM python:3.13-alpine

ENV PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN pip install --no-cache-dir flask waitress pycryptodome requests

WORKDIR /app
COPY app/ /app/

CMD ["python3", "/app/server.py"]
