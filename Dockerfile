FROM python:3.12-slim
WORKDIR /app
COPY server.py seed.py workflow.py ./
COPY static/ ./static/
COPY fixtures/ ./fixtures/
CMD ["sh", "-c", "exec python3 server.py --host 0.0.0.0 --port \"${PORT:-8080}\" --data-dir \"${EVIDENCE_DATA_DIR:-/data}\""]
