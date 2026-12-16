"""PopSign ASL v2.1에서 출처 표의 PopSign 개수만큼 단어 영상을 받고 단어 폴더마다 manifest를 만든다.

PopSign ASL v2.1은 CC BY 4.0(Georgia Tech)이다. 받은 영상은 레포에 올리지 않는다.
- 받을 단어와 split별 개수: 출처 표(vocab_sources.csv)의 popsign_train/val/test
- PopSign 폴더 이름: build_manifest.py의 POPSIGN_WORDS (예: hesheit → HE)
- 고르는 방법: split마다 영상 이름순으로, 수어자를 돌아가며 1개씩(가능하면 1명당 1개)
- 받은 파일 앞부분으로 실제 MP4인지 확인한다. 이미 받은 파일은 다시 받지 않는다.

출력: <data>/popsign/<폴더>/<split>/<파일>, <data>/popsign/<폴더>/manifest.csv
(split, signer, file, bytes, url), <data>/popsign/<폴더>/LICENSE.txt

사용법 (레포 루트에서):
    python motion/data/download_popsign.py --data C:/signbridge-data
    python motion/data/download_popsign.py --data C:/signbridge-data --dry-run   # 고를 파일만 출력
"""

from __future__ import annotations

import argparse
import csv
import http.client
import re
import sys
import urllib.request
from pathlib import Path

from build_manifest import POPSIGN_WORDS

DEFAULT_TABLE = Path(__file__).with_name("vocab_sources.csv")
BASE = "https://signdata.cc.gatech.edu/data/popsign_v2_1/game/{split}/{folder}/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; research-download)"}
SPLITS = ("train", "val", "test")
FIELDS = ["split", "signer", "file", "bytes", "url"]
LICENSE = (
    "PopSign ASL v2.1, Georgia Tech Contextual Computing Group, CC BY 4.0\n"
    "https://signdata.cc.gatech.edu/view/datasets/popsign_v2_1/index.html\n"
    "https://creativecommons.org/licenses/by/4.0/\n"
)


def wanted(table: list[dict[str, str]]) -> dict[str, dict[str, int]]:
    """PopSign 폴더 이름 → split별 받을 개수 (개수가 있는 단어만)."""
    folders = {gloss: folder for folder, gloss in POPSIGN_WORDS.items()}
    out: dict[str, dict[str, int]] = {}
    for r in table:
        counts = {s: int(r[f"popsign_{s}"]) for s in SPLITS if int(r[f"popsign_{s}"])}
        if counts:
            if r["gloss"] not in folders:
                raise KeyError(
                    f"{r['gloss']}: build_manifest.POPSIGN_WORDS에 PopSign 폴더 이름이 없음"
                )
            out[folders[r["gloss"]]] = counts
    return out


def pick(names: list[str], n: int) -> list[str]:
    """영상 이름순으로 수어자(이름의 첫 '-' 앞)를 돌아가며 1개씩 n개를 고른다."""
    by_signer: dict[str, list[str]] = {}
    for name in sorted(set(names)):
        by_signer.setdefault(name.split("-")[0], []).append(name)
    picked: list[str] = []
    while len(picked) < n and any(by_signer.values()):
        for signer in sorted(by_signer):
            if by_signer[signer] and len(picked) < n:
                picked.append(by_signer[signer].pop(0))
    return picked


def get(url: str, partial_ok: bool = False) -> bytes:
    """목록 페이지는 서버가 길이를 잘못 알려 줘서 끝이 조금 잘려도 받은 만큼 쓴다."""
    for _ in range(3):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=HEADERS), timeout=120
            ) as r:
                return r.read()
        except http.client.IncompleteRead as e:
            if partial_ok:
                return e.partial
    raise OSError("받기 실패: " + url)


def list_videos(folder: str, split: str) -> list[str]:
    listing = get(BASE.format(split=split, folder=folder), partial_ok=True).decode(
        "utf-8", "replace"
    )
    return re.findall(r'href="([^"/]+\.mp4)/?"', listing)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="레포 밖 데이터 폴더")
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument(
        "--dry-run", action="store_true", help="받지 않고 고를 파일만 출력"
    )
    args = parser.parse_args(argv)

    with args.table.open(encoding="utf-8-sig") as f:
        plan = wanted(list(csv.DictReader(f)))
    for folder, counts in plan.items():
        out = args.data / "popsign" / folder
        rows = []
        for split, n in counts.items():
            picked = pick(list_videos(folder, split), n)
            print(f"{folder} {split}: {len(picked)}/{n}")
            for name in picked:
                url = BASE.format(split=split, folder=folder) + name
                if args.dry_run:
                    print("  ", split, name)
                    continue
                target = out / split / name
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    data = get(url)
                    if b"ftyp" not in data[:16]:
                        print("영상 아님, 건너뜀:", url)
                        continue
                    target.write_bytes(data)
                rows.append(
                    {
                        "split": split,
                        "signer": name.split("-")[0],
                        "file": name,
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
        print(f"{folder}: 영상 {len(rows)}개 -> {out / 'manifest.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
