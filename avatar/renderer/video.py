"""그림을 받아 소리 없는 H.264 MP4로 쓴다 (ffmpeg 필요)."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable
from pathlib import Path

from avatar.renderer.keypoints import FPS
from avatar.renderer.stage import HEIGHT, WIDTH


def write_video(path: Path, pictures: Iterable[bytes]) -> None:
    """다 쓴 뒤에만 path에 나타난다. 중간에 실패하면 반쪽짜리 파일을 남기지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.part")
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo"]
    command += ["-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS)]
    command += ["-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast"]
    command += ["-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    command += ["-f", "mp4", str(partial)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        try:
            for picture in pictures:
                process.stdin.write(picture)
        except BrokenPipeError:
            pass  # ffmpeg가 먼저 끝난 이유는 아래 stderr에 있다
        _, error = process.communicate()
        if process.returncode:
            raise RuntimeError(f"ffmpeg 실패: {error.decode(errors='replace')[-500:]}")
        os.replace(partial, path)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
        partial.unlink(missing_ok=True)
