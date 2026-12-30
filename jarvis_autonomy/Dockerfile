FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends gosu && rm -rf /var/lib/apt/lists/* \
    && groupadd --system jarvis && useradd --system --gid jarvis --no-create-home jarvis
WORKDIR /app
COPY backend/requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY backend/ .
COPY --from=frontend /build/dist /app/static
COPY entrypoint.sh /entrypoint.sh
RUN chmod 0755 /entrypoint.sh
ENV JARVIS_MODE=ingress JARVIS_DATA_DIR=/data/jarvis PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["/entrypoint.sh"]
CMD ["uvicorn","jarvis_api.main:app","--host","0.0.0.0","--port","8099","--workers","1","--no-proxy-headers","--no-access-log"]
