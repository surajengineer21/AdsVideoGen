#!/usr/bin/env bash
# start.sh — launch the VideoGen server
set -e

echo ""
echo "  🎬  VideoGen — starting server on http://localhost:8000"
echo "  Open your browser at: http://localhost:8000"
echo ""

uvicorn api:app --host 0.0.0.0 --port 8000 --reload