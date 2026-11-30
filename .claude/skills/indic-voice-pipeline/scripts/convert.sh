#!/usr/bin/env bash
# Usage: convert.sh <input> <output.wav> [denoise]
set -euo pipefail
in="$1"; out="$2"; mode="${3:-}"
filters=()
if [[ "$mode" == "denoise" ]]; then
  filters=(-af "afftdn=nf=-25,highpass=f=100,lowpass=f=7000")
fi
ffmpeg -hide_banner -loglevel error -y -i "$in" -ac 1 -ar 16000 -t 180 "${filters[@]}" "$out"
