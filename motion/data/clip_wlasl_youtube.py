"""받아 둔 WLASL 유튜브 원본에서 단어 구간(frame_start~frame_end)만 잘라 videos/<GLOSS>/<video_id>.mp4로 저장한다.

WLASL 준비 3단계. 유튜브 영상은 연구용으로 개인 PC에서만 받아 쓰고, 레포·팀 드라이브에 올리지 않는다.
1. --write-urls: 링크 확인 CSV에서 살아 있는 유튜브 주소를 <wlasl>/youtube_raw/urls.txt로 쓴다.
2. 사람이 yt-dlp로 urls.txt의 원본을 <wlasl>/youtube_raw/에 받는다(명령은 motion/README.md).
3. 인자 없이 다시 실행하면 원본에서 단어 구간만 잘라 저장하고 videos/manifest_youtube.csv를 쓴다.
   이미 자른 영상은 그대로 두므로, 자른 뒤에는 youtube_raw/의 원본을 지워도 된다.

WLASL JSON의 프레임 번호는 JSON의 fps 기준이라 시간(초)으로 바꿔 자른다(유튜브 원본 fps가 다를 수 있음).
frame_end = -1 이면 영상 끝까지. 소리는 쓰지 않는다(화면만).

사용법 (레포 루트에서):
    python motion/data/clip_wlasl_youtube.py C:/signbridge-data/wlasl --write-urls
    python motion/data/clip_wlasl_youtube.py C:/signbridge-data/wlasl
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse


def yt_id(url: str) -> str:
    """유튜브 주소에서 영상 ID를 꺼낸다(watch?v=, youtu.be/, embed/ 모두)."""
    u = urlparse(url)
    if "youtu.be" in u.netloc:
        return u.path.strip("/")
    return parse_qs(u.query).get("v", [u.path.rsplit("/", 1)[-1]])[0]


def youtube_rows(links: Path) -> list[dict[str, str]]:
    with links.open(encoding="utf-8-sig") as f:
        return [
            r
            for r in csv.DictReader(f)
            if r["status"] == "alive" and "youtu" in r["url"]
        ]


def clip_times(inst: dict) -> tuple[float, float]:
    """WLASL 인스턴스의 프레임 구간을 초로 바꾼다. frame_end = -1이면 끝은 무한대."""
    start = (inst["frame_start"] - 1) / inst["fps"]
    end = inst["frame_end"] / inst["fps"] if inst["frame_end"] != -1 else float("inf")
    return start, end


def clip(raw: Path, target: Path, start_t: float, end_t: float) -> int:
    """raw에서 start_t~end_t초 구간의 프레임만 target에 쓴다. 쓴 프레임 수를 돌려준다."""
    import cv2  # 영상을 자를 때만 필요하다

    cap = cv2.VideoCapture(str(raw))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_MSEC, start_t * 1000)
    writer, n = None, 0
    while True:
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        ok, frame = cap.read()
        if not ok or t > end_t:
            break
        if writer is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            h, w = frame.shape[:2]
            writer = cv2.VideoWriter(
                str(target), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h)
            )
        writer.write(frame)
        n += 1
    cap.release()
    if writer:
        writer.release()
    return n


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wlasl", type=Path, help="<data>/wlasl 폴더")
    parser.add_argument("--links", type=Path, help="기본: <wlasl>/link_check_100.csv")
    parser.add_argument(
        "--write-urls", action="store_true", help="yt-dlp에 줄 urls.txt만 쓴다"
    )
    parser.add_argument(
        "--manifest", type=Path, help="기본: <wlasl>/videos/manifest_youtube.csv"
    )
    args = parser.parse_args(argv)

    raw_dir = args.wlasl / "youtube_raw"
    rows = youtube_rows(args.links or args.wlasl / "link_check_100.csv")
    if args.write_urls:
        urls = sorted({r["url"] for r in rows})
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "urls.txt").write_text(
            "".join(u + "\n" for u in urls), encoding="utf-8"
        )
        print(f"유튜브 주소 {len(urls)}개 -> {raw_dir / 'urls.txt'}")
        return 0

    wlasl = json.loads((args.wlasl / "WLASL_v0.3.json").read_text(encoding="utf-8"))
    inst = {i["video_id"]: i for e in wlasl for i in e["instances"]}
    out_rows = []
    for r in rows:
        i = inst[r["video_id"]]
        raw = next(iter(raw_dir.glob(yt_id(r["url"]) + ".*")), None)
        target = args.wlasl / "videos" / r["gloss"] / f"{r['video_id']}.mp4"
        result = "ok"
        if target.exists() and target.stat().st_size > 0:
            result = "exists"  # 이미 자른 영상은 원본을 지웠어도 그대로 쓴다
        elif raw is None or raw.suffix == ".part":
            result = "error: youtube download failed"
        elif i["frame_start"] <= 1 and i["frame_end"] == -1:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(raw, target)
        else:
            n = clip(raw, target, *clip_times(i))
            if n < 5:
                target.unlink(missing_ok=True)
                result = f"error: clip too short ({n} frames)"
        out_rows.append({**r, "path": str(target), "result": result})

    manifest = args.manifest or args.wlasl / "videos" / "manifest_youtube.csv"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        writer.writeheader()
        writer.writerows(out_rows)
    ok = sum(r["result"] in ("ok", "exists") for r in out_rows)
    print(
        f"유튜브 구간 {ok}/{len(out_rows)}개 저장, 실패 {len(out_rows) - ok}개 -> {manifest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
