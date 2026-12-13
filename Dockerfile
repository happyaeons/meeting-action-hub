ARG PYTHON_IMAGE=python:3.14-slim
FROM ${PYTHON_IMAGE}

ARG INCLUDE_AUDIO=0
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && if [ "$INCLUDE_AUDIO" = "1" ]; then apt-get install -y --no-install-recommends curl ffmpeg; fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY scripts/ scripts/
# A local checkout may omit the optional synthetic workbook.
RUN --mount=type=bind,target=/context \
    if [ -f /context/data/demo.xlsx ]; then mkdir -p data && cp /context/data/demo.xlsx data/; fi
COPY deploy/start-backend.sh /usr/local/bin/start-backend

RUN useradd --create-home --uid 10001 hub \
    && mkdir -p /data/audio /data/models \
    && chown -R hub:hub /data \
    && ln -s /data/models /app/models

ENV HUB_HOSTED=1 HUB_TEXT_ONLY=1 HUB_FETCH_MODELS=0 HUB_DB=/data/meetings.sqlite3 AUDIO_DIR=/data/audio HUB_SEED=0
USER hub
VOLUME ["/data"]
EXPOSE 8080
ENTRYPOINT ["sh", "/usr/local/bin/start-backend"]
