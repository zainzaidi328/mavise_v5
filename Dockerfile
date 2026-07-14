FROM python:3.10-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        build-essential \
        libglib2.0-0 \
        libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser
WORKDIR /app

COPY requirements-server.txt .
RUN pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements-server.txt

COPY . .
RUN mkdir -p /app/temp_uploads /app/saved_videos \
    && chown -R appuser:appuser /app

USER appuser
ENV HOME=/app \
    XDG_CACHE_HOME=/app/.cache

# Pre-download the Whisper "tiny" model into the image so startup is fast
RUN python -c "import whisper; whisper.load_model('tiny')"

# HF Spaces uses port 7860; Render injects its own $PORT
EXPOSE 7860
CMD uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860} --timeout-keep-alive 300
