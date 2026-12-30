import os
import re
import tempfile
import shutil
from urllib.parse import quote
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
import yt_dlp

app = FastAPI(title="Ressona API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

COOKIES_FILE = "/tmp/youtube_cookies.txt"

SECRET_COOKIES = "/etc/secrets/cookies.txt"  # "Secret File" do Render
_cookies_prontos = False

def get_cookiefile():
    """Prepara os cookies uma vez só, para não apagar as atualizações feitas pelo yt-dlp."""
    global _cookies_prontos
    if not _cookies_prontos:
        if os.path.exists(SECRET_COOKIES):
            # copyfile: o original é somente leitura e o yt-dlp precisa gravar na cópia
            shutil.copyfile(SECRET_COOKIES, COOKIES_FILE)
        elif os.environ.get("YOUTUBE_COOKIES", "").strip():
            with open(COOKIES_FILE, "w", encoding="utf-8") as f:
                f.write(os.environ["YOUTUBE_COOKIES"].strip() + "\n")
        else:
            return None
        _cookies_prontos = True
    return COOKIES_FILE

def mensagem_erro(e: Exception) -> str:
    if "not a bot" in str(e):
        return "O YouTube bloqueou o servidor. Atualize os cookies no Render."
    return str(e)

def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()[:100] or "audio"

@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "Ressona API",
        "cookies": bool(get_cookiefile()),
    }

@app.get("/info")
def get_info(url: str = Query(..., description="URL do YouTube")):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    cf = get_cookiefile()
    if cf:
        ydl_opts["cookiefile"] = cf

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return {
                "title": info.get("title", "Áudio do YouTube"),
                "duration": info.get("duration", 0),
                "thumbnail": info.get("thumbnail", ""),
            }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Não foi possível ler o link: {mensagem_erro(e)}")

@app.get("/formats")
def list_formats(url: str = Query(..., description="URL do YouTube")):
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
    }
    cf = get_cookiefile()
    if cf:
        ydl_opts["cookiefile"] = cf

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = [
                {
                    "id": f.get("format_id"),
                    "ext": f.get("ext"),
                    "acodec": f.get("acodec"),
                    "vcodec": f.get("vcodec"),
                    "resolution": f.get("resolution"),
                    "note": f.get("format_note"),
                }
                for f in info.get("formats", [])
            ]
            return {"title": info.get("title"), "count": len(formats), "formats": formats}
    except Exception as e:
        raise HTTPException(status_code=400, detail=mensagem_erro(e))

@app.get("/download")
def download_mp3(
    url: str = Query(..., description="URL do YouTube"),
    kbps: int = Query(192, ge=64, le=320, description="Qualidade em kbps"),
):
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
        # Codificação MP3 mais rápida (0 = melhor/lento, 9 = pior/rápido)
        "postprocessor_args": {"extractaudio": ["-compression_level", "7"]},
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(kbps),
            }
        ],
    }
    cf = get_cookiefile()
    if cf:
        ydl_opts["cookiefile"] = cf

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = sanitize_filename(info.get("title", "ressona_audio"))

        mp3_files = [f for f in os.listdir(tmpdir) if f.endswith(".mp3")]
        if not mp3_files:
            raise HTTPException(status_code=500, detail="Falha ao gerar o MP3.")

        mp3_path = os.path.join(tmpdir, mp3_files[0])
        download_name = f"{title}.mp3"

        return FileResponse(
            path=mp3_path,
            media_type="audio/mpeg",
            filename=download_name,
            headers={"X-File-Name": quote(download_name)},
            background=BackgroundTask(shutil.rmtree, tmpdir, ignore_errors=True),
        )
    except HTTPException:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Erro na conversão: {mensagem_erro(e)}")
