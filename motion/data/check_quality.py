"""키포인트 Parquet에서 영상마다 손 인식 품질을 계산하고, 학습·평가에서 뺄 영상을 고른다.

영상마다 `left_missing`, `right_missing`(spark/extract_keypoints.py 결과)으로 다음을 센다.
- hand_frames: 손이 하나라도 잡힌 프레임 수
- in_span: 첫 손 프레임 ~ 마지막 손 프레임 구간에서 손이 잡힌 비율 (앞뒤 손 내린 구간은 빼고 본다)
- max_gap: 그 구간 안에서 손을 연속으로 놓친 가장 긴 프레임 수

기준 (30fps 기준)
- 뺄 영상(drop): in_span < 0.8 이면서 max_gap > 8 (0.3초 넘게 놓침), 또는 hand_frames < 10.
  짧게 끊긴 영상은 남기고 키포인트 보간으로 메운다.
- PopSign 후보 통과(popsign_ok): in_span >= 0.8 이면서 hand_frames >= 20.
  PopSign은 영상이 짧고 손 내린 구간이 적어서 손 잡힌 프레임 수를 더 엄격하게 본다.

`--exclude-out`을 주면 role=train_eval(키포인트 파일의 role 열)인 ASL Citizen·WLASL 영상 중
drop인 것을 제외 목록(exclude_videos.csv 형식)으로 쓴다. PopSign은 popsign_picks.csv로 고르므로 넣지 않는다.
제외 목록을 다시 만들 때는 제외 전 모든 후보 영상의 키포인트가 있는 폴더를 준다.

사용법 (레포 루트에서):
    python motion/data/check_quality.py C:/signbridge-data/keypoints/all100 \
        --out C:/signbridge-data/keypoints/all100_quality.csv \
        --exclude-out motion/data/exclude_videos.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

MIN_IN_SPAN = 0.8
MAX_GAP = 8
MIN_HAND_FRAMES = 10
POPSIGN_MIN_HAND_FRAMES = 20
QUALITY_FIELDS = [
    "gloss",
    "dataset",
    "video_id",
    "role",
    "frames",
    "hand_frames",
    "in_span",
    "max_gap",
    "drop",
    "popsign_ok",
]
EXCLUDE_FIELDS = ["dataset", "video_id", "gloss", "hand_frames", "in_span", "max_gap"]


def hand_stats(left_missing, right_missing) -> dict[str, float | int]:
    """프레임별 손 놓침 여부로 hand_frames, in_span, max_gap을 센다."""
    hand = ~(np.asarray(left_missing, bool) & np.asarray(right_missing, bool))
    idx = np.flatnonzero(hand)
    stats = {"frames": len(hand), "hand_frames": len(idx), "in_span": 0.0, "max_gap": 0}
    if len(idx) == 0:
        return stats
    span = hand[idx[0] : idx[-1] + 1]
    stats["in_span"] = round(float(span.mean()), 3)
    run = 0
    for has_hand in span:
        run = 0 if has_hand else run + 1
        stats["max_gap"] = max(stats["max_gap"], run)
    return stats


def is_drop(s: dict) -> bool:
    return (s["in_span"] < MIN_IN_SPAN and s["max_gap"] > MAX_GAP) or s[
        "hand_frames"
    ] < MIN_HAND_FRAMES


def popsign_ok(s: dict) -> bool:
    return s["in_span"] >= MIN_IN_SPAN and s["hand_frames"] >= POPSIGN_MIN_HAND_FRAMES


def video_quality(path: Path) -> dict:
    d = pd.read_parquet(
        path,
        columns=[
            "gloss",
            "dataset",
            "video_id",
            "role",
            "left_missing",
            "right_missing",
        ],
    )
    s = hand_stats(d["left_missing"], d["right_missing"])
    first = d.iloc[0] if len(d) else {}
    row = {
        "gloss": first.get("gloss", path.parent.name),
        "dataset": first.get("dataset", ""),
        "video_id": str(first.get("video_id", path.stem)),
        "role": first.get("role", ""),
        **s,
    }
    row["drop"] = is_drop(s)
    row["popsign_ok"] = popsign_ok(s)
    return row


def exclude_rows(quality: list[dict]) -> list[dict]:
    """학습·평가용 ASL Citizen·WLASL 영상 중 drop인 것만 고른다 (모션 DB·PopSign 제외)."""
    rows = [
        {k: q[k] for k in EXCLUDE_FIELDS}
        for q in quality
        if q["drop"]
        and q["role"] == "train_eval"
        and q["dataset"] in ("asl_citizen", "wlasl")
    ]
    return sorted(rows, key=lambda r: (r["gloss"], r["dataset"], r["video_id"]))


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "keypoints", type=Path, help="<단어>/<dataset>_<video_id>.parquet 폴더"
    )
    parser.add_argument("--out", type=Path, required=True, help="영상별 품질 CSV")
    parser.add_argument("--exclude-out", type=Path, help="제외 목록 CSV")
    args = parser.parse_args(argv)

    files = sorted(args.keypoints.glob("*/*.parquet"))
    quality = [video_quality(f) for f in files]
    write_csv(args.out, QUALITY_FIELDS, quality)
    drops = sum(q["drop"] for q in quality)
    print(f"영상 {len(quality)}개, 뺄 영상 {drops}개 -> {args.out}")

    if args.exclude_out:
        rows = exclude_rows(quality)
        write_csv(args.exclude_out, EXCLUDE_FIELDS, rows)
        print(f"제외 목록 {len(rows)}개 -> {args.exclude_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
