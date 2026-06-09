#!/bin/bash
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env 2>/dev/null || true
uvicorn main:app --host 127.0.0.1 --port 8002 --reload
