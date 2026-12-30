import os
import re
import tempfile
import shutil
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
import yt_dlp

app = FastAPI(title="Ressona API")

# Libera o acesso para a WebView do app (file:///android_asset/)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()[:100] or "audio"

@app.get("/")
def health():
    return {"status": "ok", "service": "Ressona API"}

@app.get("/info")
def get_info(url: str = Query(..., description="URL do YouTube")):
    """Retorna título e duração para mostrar no app antes de baixar."""
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return {
                "title": info.get("title", "Áudio do YouTube"),
                "duration": info.get("duration", 0),
                "thumbnail": info.get("thumbnail", ""),
            }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Não foi possível ler o link: {str(e)}")

@app.get("/download")
def download_mp3(
    url: str = Query(..., description="URL do YouTube"),
    kbps: int = Query(192, ge=64, le=320, description="Qualidade em kbps"),
):
    """Baixa o áudio, converte para MP3 na qualidade escolhida e devolve o arquivo."""
    if kbps not in (128, 192, 320):
        kbps = 192

    tmpdir = tempfile.mkdtemp(prefix="ressona_")
    out_template = os.path.join(tmpdir, "%(title)s.%(ext)s")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": out_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(kbps),
            }
        ],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = sanitize_filename(info.get("title", "ressona_audio"))

        # Encontra o arquivo .mp3 gerado na pasta temporária
        mp3_files = [f for f in os.listdir(tmpdir) if f.endswith(".mp3")]
        if not mp3_files:
            raise HTTPException(status_code=500, detail="Falha ao gerar o MP3.")

        mp3_path = os.path.join(tmpdir, mp3_files[0])
        download_name = f"{title}.mp3"

        return FileResponse(
            path=mp3_path,
            media_type="audio/mpeg",
            filename=download_name,
            headers={"X-File-Name": download_name},
            background=BackgroundTask(shutil.rmtree, tmpdir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Erro na conversão: {str(e)}")