"""
Video Moment Finder — FastAPI Server

Upload videos, then find exact moments using images or text.
Pure visual matching via Gemini Embedding 2.
"""

import asyncio
import os
import tempfile
import time

from fastapi import FastAPI, File, Form, UploadFile, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path
from urllib.parse import quote

from video_store import VideoStore

app = FastAPI(title="Multimodal Video Moment Finder")
allowed_origins = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frame images
frames_dir = Path("./frames")
frames_dir.mkdir(exist_ok=True)
app.mount("/frames", StaticFiles(directory="frames"), name="frames")

# Serve uploaded videos
uploads_dir = Path("./uploads")
uploads_dir.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

store = VideoStore()

MAX_VIDEO_BYTES = 100 * 1024 * 1024  # 100MB limit
MAX_IMAGE_BYTES = 20 * 1024 * 1024


from typing import Optional

class TextSearchRequest(BaseModel):
    query: str
    video_id: Optional[str] = None
    top_k: int = Field(5, ge=1, le=50)


@app.post("/upload-video")
async def upload_video(
    file: UploadFile = File(...),
    fps: float = Form(1.0, gt=0, le=10),
):
    """Upload and process a video. Extracts frames and embeds each one."""
    # Each upload owns its media file, even when display filenames are equal.
    video_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=uploads_dir, prefix="video-",
            suffix=Path(file.filename or "").suffix, delete=False,
        ) as target:
            video_path = Path(target.name)
            size = 0
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(400, "Video too large (100MB max)")
                target.write(chunk)

        # ffmpeg and the embedding calls block: keep them off the event loop.
        result = await run_in_threadpool(
            store.ingest_video, str(video_path), file.filename, fps=fps,
        )
        if "error" in result:
            raise HTTPException(500, result["error"])
        return result
    except Exception:
        if video_path is not None:
            video_path.unlink(missing_ok=True)
        raise


@app.post("/find-moment")
async def find_moment(
    image: UploadFile = File(...),
    video_id: Optional[str] = Form(None),
    top_k: int = Form(5, ge=1, le=50),
):
    """Find video moments matching an uploaded image."""
    data = await image.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(400, "Image too large (20MB max)")
    mime = image.content_type or "image/jpeg"
    try:
        moments = await run_in_threadpool(
            store.find_moment, data, mime, top_k=top_k, video_id=video_id,
        )
    except Exception as e:
        raise HTTPException(500, f"Embedding error: {str(e)}")

    # Add descriptions for top moments
    for m in moments[:3]:
        try:
            m["description"] = await run_in_threadpool(store.describe_moment, m["frame_path"])
        except Exception:
            m["description"] = ""

    # Convert frame paths to URLs
    for m in moments:
        frame_path = m["frame_path"]
        # Make relative to frames dir
        rel = os.path.relpath(frame_path, "frames")
        m["frame_url"] = f"/frames/{rel}"

    return {"moments": moments, "query_type": "image"}


@app.post("/find-moment-text")
def find_moment_text(req: TextSearchRequest):
    """Find video moments matching a text description."""
    moments = store.find_moment_by_text(
        req.query, top_k=req.top_k, video_id=req.video_id,
    )

    for m in moments[:3]:
        try:
            m["description"] = store.describe_moment(m["frame_path"])
        except Exception:
            m["description"] = ""

    for m in moments:
        frame_path = m["frame_path"]
        rel = os.path.relpath(frame_path, "frames")
        m["frame_url"] = f"/frames/{rel}"

    return {"moments": moments, "query_type": "text"}


@app.get("/videos")
def list_videos():
    """List all processed videos."""
    videos = store.list_videos()
    # Add video URLs
    for v in videos:
        storage_name = v.pop("storage_name", v["filename"])
        v["video_url"] = f"/uploads/{quote(storage_name, safe='')}"
    return {"videos": videos}


@app.delete("/videos/{video_id}")
def delete_video(video_id: str):
    try:
        ok = store.delete_video(video_id)
    except Exception:
        raise HTTPException(500, "Could not delete the video, try again")
    if not ok:
        raise HTTPException(404, "Video not found")
    return {"deleted": video_id}


@app.get("/health")
def health():
    videos = store.list_videos()
    total_frames = sum(v["total_frames"] for v in videos)
    return {
        "status": "ok",
        "videos": len(videos),
        "total_frames": total_frames,
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8890"))
    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=port)
