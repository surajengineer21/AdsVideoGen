"""
generator.py — Core Veo 3.1 video generation logic.
Shared by both api.py (FastAPI server) and generate_video.py (CLI).

Duration strategy
─────────────────
Veo 3.1 supports durationSeconds: 4, 6, or 8 per call.
The UI enforces that 1080p/4k are only available at 8s.

  8s  (any resolution) → single Veo call, save result directly.

  16s (720p only)      → call 1 produces 8s clip.
                         call 2 passes that Video object via `video` param.
                         Veo returns the full 16s video — save directly.

  24s (720p only)      → call 1 → 8s, call 2 extends to 16s, call 3 extends
                         to 24s. Final call returns the complete 24s video.

Because Veo's extension returns the entire accumulated video each time,
no ffmpeg concatenation is needed for any path.
ffmpeg is kept only as a utility in case it's needed elsewhere.
"""

import logging
import mimetypes
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
log = logging.getLogger("videogen.generator")

# ─── Constants ────────────────────────────────────────────────────────────────

MODEL_ID          = "veo-3.1-generate-preview"
SEGMENT_DURATION  = 8
VALID_DURATIONS   = {8, 16, 24}
VALID_RATIOS      = {"16:9", "9:16"}
VALID_RESOLUTIONS = {"720p", "1080p", "4k"}
VIDEO_TYPES       = {"ads", "ugc", "product"}

VIDEO_TYPE_PROMPTS = {
    "ads": (
        "Create a high-impact advertisement video. The video should be visually "
        "compelling, fast-paced, and emotionally engaging. Include clear product "
        "messaging, strong call-to-action visuals, and professional cinematography. "
        "Suitable for broadcast and digital advertising platforms. "
        "Include matching background music and sound effects."
    ),
    "ugc": (
        "Create an authentic user-generated content style video. The video should "
        "feel natural, relatable, and genuine — as if filmed by a real user. "
        "Casual handheld camera aesthetic, authentic lighting, conversational tone. "
        "Perfect for social media platforms like TikTok, Instagram Reels, and YouTube Shorts. "
        "Include natural ambient sound and lifestyle audio."
    ),
    "product": (
        "Create a professional product showcase video. The video should highlight "
        "key product features, benefits, and aesthetics with clean, studio-quality visuals. "
        "Use smooth camera movements, macro close-ups, and elegant transitions. "
        "Suitable for e-commerce, landing pages, and product launch campaigns. "
        "Include subtle background music and product-appropriate sound design."
    ),
}

CONTINUATION_SUFFIX = (
    " Continue seamlessly from the previous scene. "
    "Maintain identical lighting, colour grade, camera motion, and subject positioning. "
    "Do not introduce new elements — continue the existing motion and atmosphere."
)


# ─── Request dataclass ────────────────────────────────────────────────────────

@dataclass
class VideoRequest:
    prompt:       str
    video_type:   str             = "ads"
    duration:     int             = 8
    resolution:   str             = "720p"
    aspect_ratio: str             = "16:9"
    image_bytes:  Optional[bytes] = None
    image_mime:   Optional[str]   = None
    output_dir:   str             = "./videos"


# ─── Validation ───────────────────────────────────────────────────────────────

def validate_request(req: VideoRequest) -> None:
    if not req.prompt.strip():
        raise ValueError("prompt must not be empty")
    if req.video_type not in VIDEO_TYPES:
        raise ValueError(f"video_type must be one of {VIDEO_TYPES}")
    if req.duration not in VALID_DURATIONS:
        raise ValueError(f"duration must be one of {VALID_DURATIONS}")
    if req.resolution not in VALID_RESOLUTIONS:
        raise ValueError(f"resolution must be one of {VALID_RESOLUTIONS}")
    if req.aspect_ratio not in VALID_RATIOS:
        raise ValueError(f"aspect_ratio must be one of {VALID_RATIOS}")
    if req.duration > SEGMENT_DURATION and req.resolution != "720p":
        raise ValueError(
            f"Durations above {SEGMENT_DURATION}s are only supported at 720p. "
            f"Got resolution='{req.resolution}' with duration={req.duration}s."
        )
    if req.image_mime and req.image_mime not in (
        "image/jpeg", "image/png", "image/webp", "image/gif"
    ):
        raise ValueError(f"Unsupported image type: {req.image_mime}")


# ─── Image loader ─────────────────────────────────────────────────────────────

def load_image_from_path(image_path: str) -> tuple[bytes, str]:
    """Read an image file -> (raw_bytes, mime_type)."""
    path = Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")
    mime_type, _ = mimetypes.guess_type(str(path))
    if mime_type not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        raise ValueError(f"Unsupported image type '{mime_type}'")
    return path.read_bytes(), mime_type


# ─── Polling helper ───────────────────────────────────────────────────────────

def _poll(client: genai.Client, operation) -> object:
    """Block until *operation* is done, polling every 10 s."""
    while not operation.done:
        time.sleep(10)
        operation = client.operations.get(operation)
    return operation


# ─── Public entry point ───────────────────────────────────────────────────────

def run_generation(req: VideoRequest) -> list[Path]:
    """
    Generate a video of the requested duration and save to disk.

    Single call (8s, any resolution):
        One generate_videos() call. Save the result.

    Extension chain (16s or 24s, 720p only):
        Each call passes the previous generated Video object via the `video`
        param. Veo extends the clip and returns the FULL accumulated video
        each time — so only the final call's output needs to be saved.
        No concatenation required.

    Returns [final_output_path].
    """
    validate_request(req)

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "No API key found. Set the GEMINI_API_KEY environment variable."
        )

    client    = genai.Client(api_key=api_key)
    n_segs    = req.duration // SEGMENT_DURATION   # 8->1, 16->2, 24->3
    timestamp = int(time.time())

    output_dir = Path(req.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    type_context = VIDEO_TYPE_PROMPTS[req.video_type]
    base_prompt  = f"{type_context}\n\nUser request: {req.prompt}"

    final_name = (
        f"{req.video_type}_veo31_"
        f"{req.resolution}_{req.duration}s_"
        f"{timestamp}.mp4"
    )
    final_path = output_dir / final_name

    log.info(
        "Generation plan: type=%s | %ds (%d segment(s)) | %s | %s",
        req.video_type, req.duration, n_segs, req.resolution, req.aspect_ratio,
    )

    prev_video_obj = None   # holds the Video object returned by each call

    for seg_idx in range(n_segs):
        # First segment uses the base prompt; continuations append the suffix
        prompt = base_prompt if seg_idx == 0 else base_prompt + CONTINUATION_SUFFIX

        gen_config = types.GenerateVideosConfig(
            aspect_ratio=req.aspect_ratio,
            duration_seconds=SEGMENT_DURATION,
            resolution=req.resolution
        )

        kwargs: dict = dict(
            model=MODEL_ID,
            prompt=prompt,
            config=gen_config,
        )

        if seg_idx == 0:
            # Optional user-supplied reference image anchors the first frame
            if req.image_bytes and req.image_mime:
                kwargs["image"] = types.Image(
                    image_bytes=req.image_bytes,
                    mime_type=req.image_mime,
                )
        else:
            # Pass the previous Video object — Veo extends it natively
            # and returns the complete accumulated video in the response
            kwargs["video"] = prev_video_obj

        log.info(
            "Segment %d/%d — seed=%s",
            seg_idx + 1, n_segs,
            "video" if prev_video_obj else ("image" if req.image_bytes else "none"),
        )

        operation = _poll(client, client.models.generate_videos(**kwargs))

        if not operation.response or not operation.response.generated_videos:
            raise RuntimeError(f"Segment {seg_idx + 1}/{n_segs} returned no video.")

        gen_video = operation.response.generated_videos[0]

        # Keep the Video object for the next extension call
        prev_video_obj = gen_video.video

        log.info("Segment %d/%d complete.", seg_idx + 1, n_segs)

    # The final call's response IS the complete video — download and save once
    log.info("Downloading final video -> %s", final_name)
    client.files.download(file=prev_video_obj)
    prev_video_obj.save(str(final_path))

    log.info("Done -> %s", final_path)
    return [final_path]
