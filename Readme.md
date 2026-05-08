# 🎬 AdsVideoGen — Full-Stack AI Video Generator

Generates ads, UGC, and product videos via Google Gemini Veo 3.1.
The HTML frontend talks to a FastAPI backend which calls the Gemini API.

---

## Architecture

```
Browser (localhost:8000)
        │
        │  POST /generate-video
        │  FormData: prompt, video_type, duration,
        │            resolution, aspect_ratio, image?
        ▼
  api.py  (FastAPI + uvicorn)
        │
        │  calls run_generation()
        ▼
  generator.py  (shared core logic)
        │
        │  google-genai SDK → polls until done
        ▼
  Google Gemini Veo 3.1 API
        │
        │  returns .mp4
        ▼
  saved to  videos/<filename>.mp4
        │
        │  { "video_url": "/videos/<filename>.mp4" }
        ▼
  Browser fetches /videos/<filename>.mp4
  and plays it in the <video> element
```

---

## Project structure

```
videogen/
├── api.py              ← FastAPI server (the bridge)
├── generator.py        ← Core Veo 3.1 logic (shared)
├── generate_video.py   ← CLI tool (still works standalone)
├── static/
│   └── videogen.html   ← Frontend (served at GET /)
├── videos/             ← Generated .mp4s (auto-created)
├── requirements.txt
└── start.sh
```

---

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your Gemini API key
export GEMINI_API_KEY="your_key_here"
```

---

## Run

```bash
# Option A — convenience script
bash start.sh

# Option B — directly
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

Then open **http://localhost:8000** in your browser.

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET`  | `/`  | Serves the HTML UI |
| `POST` | `/generate-video` | Triggers video generation |
| `GET`  | `/videos/{filename}` | Streams a saved .mp4 |
| `GET`  | `/health` | Health check + API key status |

### POST `/generate-video` — form fields

| Field | Type | Default | Options |
|-------|------|---------|---------|
| `prompt` | string | required | Any text |
| `video_type` | string | `ads` | `ads`, `ugc`, `product` |
| `duration` | int | `8` | `8`, `16`, `24` |
| `resolution` | string | `720p` | `720p`, `1080p`, `4k` |
| `aspect_ratio` | string | `16:9` | `16:9`, `9:16` |
| `files` | file[] | optional | JPEG/PNG/WEBP reference image |

### Example response

```json
{
  "video_url": "/videos/ads_veo31_1080p_16s_1748900000_0.mp4",
  "filename":  "ads_veo31_1080p_16s_1748900000_0.mp4",
  "all_files": ["ads_veo31_1080p_16s_1748900000_0.mp4"],
  "config": {
    "prompt":       "Luxury perfume bottle",
    "video_type":   "product",
    "duration":     16,
    "resolution":   "1080p",
    "aspect_ratio": "16:9",
    "with_image":   true
  }
}
```

---

## CLI (optional, still works)

```bash
python generate_video.py -p "Smartwatch reveal" -t ads
python generate_video.py -p "Perfume bottle" -t product -i ref.png --duration 16 --resolution 1080p
```

---

## Interactive API docs

FastAPI auto-generates docs at:  
`http://localhost:8000/docs`