"""WLASL 영상 중 직접 받을 수 있는 것(유튜브 제외)만 레포 밖 폴더로 받는다.

WLASL 준비 2단계 (1단계: check_wlasl_links.py, 3단계: clip_wlasl_youtube.py).

WLASL은 C-UDA(연구용) 라이선스다. 받은 영상은 레포에 올리지 않는다.
유튜브 영상은 이 스크립트로 받지 않는다(clip_wlasl_youtube.py와 motion/README.md 참고).

입력: check_wlasl_links.py가 만든 링크 확인 CSV (status=alive 인 것만 받는다)
출력: <out>/<GLOSS>/<video_id>.<확장자>, <out>/manifest.csv

사용법 (레포 루트에서):
    python motion/data/download_wlasl.py --links C:/signbridge-data/wlasl/link_check_100.csv \
        --out C:/signbridge-data/wlasl/videos
"""

from __future__ import annotations

import argparse
import csv
import http.client
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; signbridge-download)"}
EXCLUDED_SOURCES = {"asllex"}  # ASL-LEX와 같은 영상: 모션 DB용이라 학습에서 뺀다
VIDEO_MARKERS = (b"ftyp", b"moov", b"mdat", b"wide", b"free")  # MP4/MOV 상자 이름
WEBM_MAGIC = b"\x1a\x45\xdf\xa3"


def is_video(path: Path) -> bool:
    """파일 앞부분으로 MP4/MOV/WebM 영상인지 본다 (200 응답에 HTML을 주는 사이트가 있다)."""
    with path.open("rb") as f:
        head = f.read(64)
    return head.startswith(WEBM_MAGIC) or any(m in head[:16] for m in VIDEO_MARKERS)


def target_path(out: Path, row: dict[str, str]) -> Path:
    ext = Path(urlparse(row["url"]).path).suffix.lower() or ".mp4"
    return out / row["gloss"] / f"{row['video_id']}{ext}"


def fetch(item: tuple[dict[str, str], Path]) -> tuple[dict[str, str], Path, str]:
    row, path = item
    if path.exists() and path.stat().st_size > 0:
        if is_video(path):
            return row, path, "exists"
        path.unlink()  # 예전에 받은 영상 아닌 파일(HTML 등)은 지운다
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    try:
        req = urllib.request.Request(row["url"], headers=HEADERS)
        with urllib.request.urlopen(req, timeout=60) as resp, tmp.open("wb") as f:
            shutil.copyfileobj(resp, f)
        if not is_video(tmp):
            tmp.unlink()
            return row, path, "error: not a video"
        tmp.replace(path)
        return row, path, "ok"
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
    ) as e:  # 실패한 것은 manifest에 남기고 다음으로 넘어간다
        tmp.unlink(missing_ok=True)
        return row, path, f"error: {type(e).__name__}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--links", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--manifest", type=Path, help="기본: <out>/manifest.csv")
    args = parser.parse_args(argv)

    with args.links.open(encoding="utf-8-sig") as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if r["status"] == "alive"
            and "youtu" not in r["url"]
            and r["source"] not in EXCLUDED_SOURCES
        ]
    items = [(r, target_path(args.out, r)) for r in rows]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(fetch, items))

    manifest = args.manifest or args.out / "manifest.csv"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "gloss",
                "video_id",
                "signer_id",
                "source",
                "split",
                "path",
                "bytes",
                "result",
            ]
        )
        for row, path, result in results:
            size = path.stat().st_size if path.exists() else 0
            writer.writerow(
                [
                    row["gloss"],
                    row["video_id"],
                    row["signer_id"],
                    row["source"],
                    row["split"],
                    path,
                    size,
                    result,
                ]
            )

    ok = sum(r[2] in ("ok", "exists") for r in results)
    total_bytes = sum(r[1].stat().st_size for r in results if r[1].exists())
    print(f"받음 {ok}/{len(results)}개, {total_bytes / 1e6:.0f}MB -> {args.out}")
    failed = [r for r in results if r[2].startswith("error")]
    if failed:
        print(f"실패 {len(failed)}개 (manifest.csv의 result 칸 참고)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
