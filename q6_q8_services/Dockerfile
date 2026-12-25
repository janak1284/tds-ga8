FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    SQLITE_PATH=/data/app.db

# Create non-root user expected by Hugging Face Spaces
RUN useradd -m -u 1000 user \
    && mkdir -p /app /data \
    && chown -R user:user /app /data

WORKDIR /app

COPY --chown=user:user requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY --chown=user:user __init__.py app.py attest.py codebreaker.py config.py db.py ledger.py merkle.py start.sh ./
RUN chmod +x /app/start.sh

USER user

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('PORT', '7860') + '/health', timeout=3)" || exit 1

CMD ["./start.sh"]
