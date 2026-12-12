"""단어별 출처 표에 맞춰 키포인트 추출에 쓸 영상 목록(manifest CSV)을 만든다.

입력은 모두 레포 밖 데이터 폴더(--data)에 있다. 영상은 레포에 넣지 않는다.
- ASL Citizen: <data>/asl-citizen/videos/manifest.csv  (gloss, split, participant, use, path)
- WLASL:       <data>/wlasl/videos/manifest.csv, manifest_youtube.csv  (gloss, video_id, signer_id, split, path)
- PopSign:     <data>/popsign/<word>/manifest.csv  (split, signer, file)
- 단어별 출처 표: --table, 기본값은 이 폴더의 vocab_sources.csv
  (gloss, motion_db, wlasl, citizen_*, popsign_*). 단어 목록은 llm/vocab/vocab_100.csv와 같다.

규칙
- role=motion_db: 모션 DB용 영상(단어당 1개). ASL Citizen 기준 수어자 P52, 표에서 motion_db=WLASL이면
  WLASL 직접 링크 영상 중 해상도가 가장 큰 것. 모션 DB 영상은 인식 모델 학습·평가에 쓰지 않는다.
- role=train_eval: 학습·평가용. WLASL은 표의 개수만큼 직접 링크 영상 → 유튜브 순, video_id 순으로 고른다.
- 표의 개수와 실제 목록이 다르면 경고를 내고, --strict면 실패한다.

사용법 (레포 루트에서):
    python motion/data/build_manifest.py --data C:/signbridge-data \
        --words HAPPY,SAD,BOOK,FISH,SKY --out C:/signbridge-data/manifests/test5.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

FIELDS = ["gloss", "dataset", "video_id", "signer", "split", "role", "path"]
SEED_SIGNER = "P52"
DEFAULT_TABLE = Path(__file__).with_name("vocab_sources.csv")
# PopSign 폴더 이름 → 우리 글로스
POPSIGN_WORDS = {"sky": "SKY", "say": "SAY", "donkey": "DONKEY", "hesheit": "HE"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def table_gloss(raw: str) -> str:
    """표의 'FAIRY→WOMAN' 같은 표기는 앞쪽(우리 글로스)만 쓴다."""
    return raw.split("→")[0].strip()


def citizen_rows(data: Path) -> list[dict[str, str]]:
    rows = []
    for r in read_csv(data / "asl-citizen" / "videos" / "manifest.csv"):
        rows.append(
            {
                "gloss": r["gloss"],
                "dataset": "asl_citizen",
                "video_id": Path(r["file"]).stem,
                "signer": r["participant"],
                "split": r["split"],
                "role": "motion_db"
                if r["participant"] == SEED_SIGNER
                else "train_eval",
                "path": r["path"],
            }
        )
    return rows


def video_area(path: str) -> int:
    import cv2

    cap = cv2.VideoCapture(path)
    area = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) * cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return area


def pick_wlasl(
    candidates: list[dict[str, str]], n_train: int, need_motion: bool, area=video_area
) -> list[dict[str, str]]:
    """한 단어의 WLASL 후보에서 모션 DB 1개(필요하면)와 학습·평가 n_train개를 고른다."""
    ordered = sorted(
        candidates, key=lambda r: (r["youtube"] == "1", int(r["video_id"]))
    )
    picked = []
    if need_motion:
        direct = [r for r in ordered if r["youtube"] == "0"] or ordered
        best = max(direct, key=lambda r: area(r["path"]))
        picked.append({**best, "role": "motion_db"})
        ordered = [r for r in ordered if r is not best]
    picked += [{**r, "role": "train_eval"} for r in ordered[:n_train]]
    return picked


def wlasl_candidates(data: Path) -> dict[str, list[dict[str, str]]]:
    folder = data / "wlasl" / "videos"
    out: dict[str, list[dict[str, str]]] = {}
    for name, youtube in (("manifest.csv", "0"), ("manifest_youtube.csv", "1")):
        for r in read_csv(folder / name):
            if r["result"] not in ("ok", "exists"):
                continue
            out.setdefault(r["gloss"], []).append(
                {
                    "gloss": r["gloss"],
                    "dataset": "wlasl",
                    "video_id": r["video_id"],
                    "signer": r["signer_id"],
                    "split": r["split"],
                    "path": r["path"],
                    "youtube": youtube,
                }
            )
    return out


def popsign_rows(data: Path) -> list[dict[str, str]]:
    rows = []
    for folder, gloss in POPSIGN_WORDS.items():
        manifest = data / "popsign" / folder / "manifest.csv"
        if not manifest.exists():
            continue
        for r in read_csv(manifest):
            rows.append(
                {
                    "gloss": gloss,
                    "dataset": "popsign",
                    "video_id": Path(r["file"]).stem,
                    "signer": r["signer"],
                    "split": r["split"],
                    "role": "train_eval",
                    "path": str(manifest.parent / r["split"] / r["file"]),
                }
            )
    return rows


def expected_counts(t: dict[str, str]) -> Counter:
    """표 한 줄에서 (dataset, role, split)별 기대 개수. WLASL은 split 구분 없이 센다."""
    want = Counter()
    for s in ("train", "val", "test"):
        want["asl_citizen", "train_eval", s] = int(t[f"citizen_{s}"])
        want["popsign", "train_eval", s] = int(t[f"popsign_{s}"])
    want["wlasl", "train_eval", "*"] = int(t["wlasl"])
    if t["motion_db"] == "P52":
        want["asl_citizen", "motion_db", "*"] = 1
    else:
        want["wlasl", "motion_db", "*"] = 1
    return +want


def actual_counts(rows: list[dict[str, str]]) -> Counter:
    got = Counter()
    for r in rows:
        split = (
            r["split"] if r["role"] == "train_eval" and r["dataset"] != "wlasl" else "*"
        )
        got[r["dataset"], r["role"], split] += 1
    return got


def build(
    data: Path, table: list[dict[str, str]], words: list[str] | None
) -> tuple[list, list]:
    tables = {table_gloss(t["gloss"]): t for t in table}
    words = words or list(tables)
    citizen = citizen_rows(data)
    popsign = popsign_rows(data)
    wlasl = wlasl_candidates(data)

    manifest, problems = [], []
    for gloss in words:
        t = tables[gloss]
        rows = [r for r in citizen + popsign if r["gloss"] == gloss]
        rows += pick_wlasl(
            wlasl.get(gloss, []), int(t["wlasl"]), t["motion_db"] == "WLASL"
        )
        want, got = expected_counts(t), actual_counts(rows)
        if want != got:
            problems.append((gloss, dict(want), dict(got)))
        manifest += [{k: r[k] for k in FIELDS} for r in rows]
    return manifest, problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument(
        "--words", default="", help="쉼표로 구분, 비우면 표의 모든 단어"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--strict", action="store_true", help="표와 개수가 다르면 실패")
    args = parser.parse_args(argv)

    words = [w.strip().upper() for w in args.words.split(",") if w.strip()] or None
    manifest, problems = build(args.data, read_csv(args.table), words)
    for gloss, want, got in problems:
        print(f"경고: {gloss} 표와 개수가 다름\n  표   {want}\n  실제 {got}")
    if problems and args.strict:
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(manifest)
    roles = Counter(r["role"] for r in manifest)
    sources = Counter(r["dataset"] for r in manifest)
    print(
        f"단어 {len({r['gloss'] for r in manifest})}개, 영상 {len(manifest)}개 "
        f"(모션 DB {roles['motion_db']}, 학습·평가 {roles['train_eval']}) {dict(sources)}"
    )
    print(f"저장: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
