"""파일로 바로 영상 만들기 (레포 루트에서):

python -m avatar.renderer --motion sign.motion.json --keypoints keypoints.json --out page1.mp4
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from avatar.renderer.keypoints import FPS, read_motion
from avatar.renderer.pipeline import Renderer
from avatar.renderer.service import motion_validator


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="sign.motion → 수어 영상")
    parser.add_argument("--motion", type=Path, required=True, help="sign.motion JSON")
    parser.add_argument("--keypoints", type=Path, required=True, help="Redis 문서 JSON")
    parser.add_argument("--out", type=Path, required=True, help="만들 MP4")
    args = parser.parse_args(argv)
    message = json.loads(args.motion.read_text(encoding="utf-8"))
    motion_validator().validate(message)
    document = json.loads(args.keypoints.read_text(encoding="utf-8"))
    motion = read_motion(message, document)
    renderer = Renderer()
    started = time.monotonic()
    frames = renderer.render(motion, args.out)
    spent = time.monotonic() - started
    print(f"{args.out}: {frames / FPS:.1f}초 영상, {spent:.1f}초 걸림")
    print(f"그린 장치: {renderer.stage.device}")


if __name__ == "__main__":
    main()
