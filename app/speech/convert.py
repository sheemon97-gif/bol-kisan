"""ffmpeg helpers. All audio goes to 16 kHz mono wav before ASR."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

DENOISE = "afftdn=nf=-25,highpass=f=100,lowpass=f=7000"


class AudioError(Exception):
    pass


def _require(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise AudioError(f"{tool} not installed (brew install ffmpeg)")
    return path


def to_wav16k(data: bytes, max_seconds: int = 180, denoise: bool = False) -> bytes:
    ffmpeg = _require("ffmpeg")
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in", Path(d) / "out.wav"
        src.write_bytes(data)
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-t",
            str(max_seconds),
        ]
        if denoise:
            cmd += ["-af", DENOISE]
        cmd.append(str(dst))
        r = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
        if r.returncode != 0:
            raise AudioError(r.stderr.decode(errors="ignore")[:300])
        return dst.read_bytes()


def duration_seconds(data: bytes) -> float:
    ffprobe = _require("ffprobe")
    with tempfile.NamedTemporaryFile() as f:
        f.write(data)
        f.flush()
        r = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f.name],
            capture_output=True,
            timeout=30,
            check=False,
        )
    try:
        return float(r.stdout.decode().strip())
    except ValueError:
        # webm from MediaRecorder often has no duration header; decode to find out
        wav = to_wav16k(data, max_seconds=3600)
        return max(0.0, (len(wav) - 44) / 32000)  # 16 kHz * 2 bytes mono
