#!/usr/bin/env bash
# Encode once (into RAM), then publish on a loop via RTSP with -c copy.
# Usage: ./publish-loop.sh <input-file> [stream-name]
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <input-file> [stream-name]" >&2
  exit 1
fi

INPUT=$1
STREAM=${2:-stream}
PORT=${MEDIAMTX_PORT:-8554}

# .mkv handles loop seams gracefully; /dev/shm keeps it in RAM only
TMP_OUT="/dev/shm/nvr-loop-$$.mkv"

cleanup() { rm -f "$TMP_OUT"; }
trap cleanup EXIT

echo ">> encoding $INPUT (once) into $TMP_OUT ..."
ffmpeg -hide_banner -y \
  -i "$INPUT" \
  -vf scale=1280:270 \
  -c:v libx264 -preset veryfast -tune zerolatency -crf 25 \
  -g 50 \
  "$TMP_OUT"

echo ">> publishing to rtsp://localhost:$PORT/$STREAM (looped, copy-only)"
exec ffmpeg -hide_banner \
  -re -stream_loop -1 \
  -i "$TMP_OUT" \
  -c copy \
  -f rtsp -rtsp_transport tcp "rtsp://localhost:$PORT/$STREAM"
