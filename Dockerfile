FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/data/hf \
    DB_PATH=/data/bot.db

# ffmpeg: decodes Telegram voice notes (ogg/opus) for faster-whisper
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY interviewbot ./interviewbot

# Non-root user; /data is the persistent volume (SQLite DB + Whisper model cache)
RUN useradd -u 10001 -m bot && mkdir /data && chown 10001:10001 /data
USER 10001
VOLUME /data

CMD ["python", "-m", "interviewbot"]
