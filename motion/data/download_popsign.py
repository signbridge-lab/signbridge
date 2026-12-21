"""PopSign ASL v2.1에서 popsign_picks.csv에 적힌 영상을 받고 단어 폴더마다 manifest를 만든다.

PopSign ASL v2.1은 CC BY 4.0(Georgia Tech)이다. 받은 영상은 레포에 올리지 않는다.
- 받을 영상: 이 폴더의 popsign_picks.csv (gloss, folder, split, file). PopSign 폴더 이름은
  우리 글로스와 다를 수 있다(예: HE → hesheit, MY → minemy).
- 고른 방법(#96): 한 손 수어 단어만 쓴다(PopSign은 휴대폰을 든 셀카라 한 손만 나와서 두 손 수어는
  동작이 다르다). 후보 영상의 키포인트를 먼저 뽑아 check_quality.py의 popsign_ok를 통과한 것 중에서
  수어자가 몰리지 않게 골랐다. 개수는 출처 표 popsign_train/val/test와 같아야 한다(build_manifest가 확인).
- 받은 파일 앞부분으로 실제 MP4인지 확인한다. 이미 받은 파일은 다시 받지 않는다.

출력: <data>/popsign/<폴더>/<split>/<파일>, <data>/popsign/<폴더>/manifest.csv
(split, signer, file, bytes, url), <data>/popsign/<폴더>/LICENSE.txt

사용법 (레포 루트에서):
    python motion/data/download_popsign.py --data C:/signbridge-data
    python motion/data/download_popsign.py --data C:/signbridge-data --dry-run   # 받을 파일만 출력
"""

from __future__ import annotations

import argparse
import csv
import http.client
import sys
import urllib.request
from pathlib import Path

DEFAULT_PICKS = Path(__file__).with_name("popsign_picks.csv")
BASE = "https://signdata.cc.gatech.edu/data/popsign_v2_1/game/{split}/{folder}/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; research-download)"}
FIELDS = ["split", "signer", "file", "bytes", "url"]
LICENSE = (
    "PopSign ASL v2.1, Georgia Tech Contextual Computing Group, CC BY 4.0\n"
    "https://signdata.cc.gatech.edu/view/datasets/popsign_v2_1/index.html\n"
    "https://creativecommons.org/licenses/by/4.0/\n"
)


def plan(picks: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    """popsign_picks.csv 행을 PopSign 폴더별로 묶는다."""
    out: dict[str, list[dict[str, str]]] = {}
    for r in picks:
        out.setdefault(r["folder"], []).append(r)
    return out


def get(url: str) -> bytes:
    """끝까지 못 받으면(IncompleteRead) 세 번까지 다시 받는다."""
    for _ in range(3):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=HEADERS), timeout=120
            ) as r:
                return r.read()
        except http.client.IncompleteRead:
            continue
    raise OSError("받기 실패: " + url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="레포 밖 데이터 폴더")
    parser.add_argument("--picks", type=Path, default=DEFAULT_PICKS)
    parser.add_argument(
        "--dry-run", action="store_true", help="받지 않고 받을 파일만 출력"
    )
    args = parser.parse_args(argv)

    with args.picks.open(encoding="utf-8-sig") as f:
        folders = plan(list(csv.DictReader(f)))
    for folder, picks in folders.items():
        out = args.data / "popsign" / folder
        rows = []
        for r in picks:
            url = BASE.format(split=r["split"], folder=folder) + r["file"]
            if args.dry_run:
                print("  ", folder, r["split"], r["file"])
                continue
            target = out / r["split"] / r["file"]
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                data = get(url)
                if b"ftyp" not in data[:16]:
                    print("영상 아님, 건너뜀:", url)
                    continue
                target.write_bytes(data)
            rows.append(
                {
                    "split": r["split"],
                    "signer": r["file"].split("-")[0],
                    "file": r["file"],
                    "bytes": target.stat().st_size,
                    "url": url,
                }
            )
        if args.dry_run:
            continue
        with (out / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        (out / "LICENSE.txt").write_text(LICENSE, encoding="utf-8")
        print(f"{folder}: 영상 {len(rows)}/{len(picks)}개 -> {out / 'manifest.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
