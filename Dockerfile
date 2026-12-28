# Hello60: one small image for the live link (T-16). Build: docker build -t hello60 .
FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HELLO60_NO_DOTENV=1 PORT=8000
WORKDIR /app
RUN useradd --create-home --uid 10001 app
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY hello60 ./hello60
COPY config ./config
COPY knowledge ./knowledge
COPY rules ./rules
COPY prompts ./prompts
COPY demo ./demo
COPY db ./db
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/health', timeout=2)"
# With Postgres (DATABASE_URL) any worker can serve any session, so run two; in memory, one.
CMD ["sh", "-c", "W=${WEB_CONCURRENCY:-$([ -n \"$DATABASE_URL\" ] && echo 2 || echo 1)}; exec uvicorn hello60.app:app --host 0.0.0.0 --port ${PORT} --workers $W --no-proxy-headers --no-server-header"]
