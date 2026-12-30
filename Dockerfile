FROM python:3.11-slim

# Instala o ffmpeg (necessário para converter para MP3)
RUN apt-get update && apt-get install -y ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

# Porta padrão (7860 para Hugging Face Spaces; Render usa $PORT)
ENV PORT=7860
CMD sh -c "yt-dlp -U || true; uvicorn main:app --host 0.0.0.0 --port ${PORT}"