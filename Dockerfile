FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl ffmpeg libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY scripts/ scripts/
COPY data/ data/
COPY deploy/start-backend.sh /usr/local/bin/start-backend

RUN useradd --create-home --uid 10001 hub \
    && mkdir -p /data/audio /data/models \
    && chown -R hub:hub /data \
    && ln -s /data/models /app/models

ENV HUB_HOSTED=1 HUB_DB=/data/meetings.sqlite3 AUDIO_DIR=/data/audio HUB_SEED=0
USER hub
VOLUME ["/data"]
EXPOSE 8080
ENTRYPOINT ["sh", "/usr/local/bin/start-backend"]
