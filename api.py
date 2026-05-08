"""
api.py — FastAPI server for the VideoGen application.

Routes:
  GET  /                      → serves videogen.html (the UI)
  POST /generate-video        → triggers Veo 3.1 generation, returns video URL
  GET  /videos/{filename}     → streams the saved .mp4 back to the browser
  GET  /health                → simple health-check
"""

import logging
import mimetypes
import os
from pathlib import Path
from typing import Optional, Union

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from generator import (
    VALID_DURATIONS,
    VALID_RATIOS,
    VALID_RESOLUTIONS,
    VIDEO_TYPES,
    VideoRequest,
    run_generation,
)

# ─── Logging ──────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("videogen")

# ─── Paths ────────────────────────────────────────────────────────────────────

BASE_DIR    = Path(__file__).parent
STATIC_DIR  = BASE_DIR / "static"
VIDEOS_DIR  = BASE_DIR / "videos"

STATIC_DIR.mkdir(exist_ok=True)
VIDEOS_DIR.mkdir(exist_ok=True)

# ─── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="VideoGen API",
    description="AI video generation powered by Google Gemini Veo 3.1",
    version="1.0.0",
)

# Allow the HTML page (same or different origin) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve generated videos as static files at /videos/<filename>
app.mount("/videos", StaticFiles(directory=str(VIDEOS_DIR)), name="videos")


# ─── Routes ───────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def serve_ui():
    """Serve the HTML frontend."""
    html_path = STATIC_DIR / "videogen.html"
    if not html_path.exists():
        raise HTTPException(
            status_code=404,
            detail="videogen.html not found in static/. "
                   "Make sure you copied it to the static/ folder.",
        )
    return FileResponse(str(html_path), media_type="text/html")


@app.get("/health")
async def health():
    api_key_set = bool(
        os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    )
    return {
        "status": "ok",
        "api_key_configured": api_key_set,
        "videos_dir": str(VIDEOS_DIR),
    }


@app.post("/generate-video")
async def generate_video(
    prompt:       str            = Form(...),
    video_type:   str            = Form("ads"),
    duration:     int            = Form(8),
    resolution:   str            = Form("720p"),
    aspect_ratio: str            = Form("16:9"),
    # Accept single UploadFile or list — browsers send one file at a time
    files:        Optional[Union[UploadFile, list[UploadFile]]] = File(None),
):
    """
    Accept form data from the browser, call Veo 3.1, save the video,
    and return { video_url, filename, config }.
    """

    # ── Normalise to flat list (handles single file or multi-upload) ──────────
    if files is None:
        file_list: list[UploadFile] = []
    elif not isinstance(files, list):
        file_list = [files]
    else:
        file_list = list(files)

    # ── Validate params ───────────────────────────────────────────────────────
    if video_type not in VIDEO_TYPES:
        raise HTTPException(400, f"video_type must be one of {sorted(VIDEO_TYPES)}")
    if duration not in VALID_DURATIONS:
        raise HTTPException(400, f"duration must be one of {sorted(VALID_DURATIONS)}")
    if resolution not in VALID_RESOLUTIONS:
        raise HTTPException(400, f"resolution must be one of {sorted(VALID_RESOLUTIONS)}")
    if aspect_ratio not in VALID_RATIOS:
        raise HTTPException(400, f"aspect_ratio must be one of {sorted(VALID_RATIOS)}")

    # ── Read optional reference image ─────────────────────────────────────────
    image_bytes: Optional[bytes] = None
    image_mime:  Optional[str]   = None

    for upload in file_list:
        if upload and upload.filename:
            mime, _ = mimetypes.guess_type(upload.filename)
            if not mime:
                mime = upload.content_type or ""
            if mime.startswith("image/"):
                image_bytes = await upload.read()
                image_mime  = mime
                log.info("Reference image received: %s (%s)", upload.filename, mime)
                break

    # ── Build request ─────────────────────────────────────────────────────────
    req = VideoRequest(
        prompt       = prompt,
        video_type   = video_type,
        duration     = duration,
        resolution   = resolution,
        aspect_ratio = aspect_ratio,
        image_bytes  = image_bytes,
        image_mime   = image_mime,
        output_dir   = str(VIDEOS_DIR),
    )

    log.info(
        "Generation job → type=%s | %ss | %s | %s | image=%s",
        video_type, duration, resolution, aspect_ratio,
        "yes" if image_bytes else "no",
    )

    # ── Run generation (blocking — Veo polls until done) ──────────────────────
    try:
        saved_paths = run_generation(req)
    except EnvironmentError as exc:
        log.error("API key error: %s", exc)
        raise HTTPException(500, str(exc))
    except ValueError as exc:
        log.error("Validation error: %s", exc)
        raise HTTPException(400, str(exc))
    except RuntimeError as exc:
        log.error("Generation error: %s", exc)
        raise HTTPException(502, str(exc))
    except Exception as exc:
        log.exception("Unexpected error during generation")
        raise HTTPException(500, f"Unexpected error: {exc}")

    if not saved_paths:
        raise HTTPException(502, "No video files were produced.")

    # ── Return the first video URL ────────────────────────────────────────────
    first = saved_paths[0]
    video_url = f"/videos/{first.name}"

    log.info("Done → saved %d video(s). First: %s", len(saved_paths), first.name)

    return JSONResponse({
        "video_url": video_url,
        "filename":  first.name,
        "all_files": [p.name for p in saved_paths],
        "config": {
            "prompt":       prompt,
            "video_type":   video_type,
            "duration":     duration,
            "resolution":   resolution,
            "aspect_ratio": aspect_ratio,
            "with_image":   image_bytes is not None,
        },
    })


# ─── Dev entrypoint ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="0.0.0.0", port=8000, reload=True)