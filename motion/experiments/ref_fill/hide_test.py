"""[시험용] 가리고 되살리는 시험: 잘 잡힌 손 프레임을 일부러 가리고 메운 뒤, 원래 값과 얼마나 다른지 잰다.

`ref_fill.py`의 메우기가 얼마나 정확한지, 직선으로 잇는 것보다 나은지 보려고 만들었다.
오차는 점 21개의 화면상 평균 거리를 손바닥 길이(손목~가운뎃손가락 뿌리)로 나눈 값이다.

시험 종류
- innerNN: 손이 이어서 잡힌 구간 안에서 NN프레임을 가린다. 앞뒤 프레임이 남아 있다.
  line은 다른 영상을 안 쓰고 앞뒤만 이은 것, ref는 `ref_fill.py`의 규칙대로 메운 것.
- open(one end): 가장 길게 잡힌 구간의 가운데부터 끝까지 가린다. 앞쪽 끝만 남는다.
- none(no end): 그 손을 전부 가린다. 다른 영상만 보고 메운다.

사용법 (레포 루트에서):
    python motion/experiments/ref_fill/hide_test.py \
        --keypoints C:/signbridge-data/keypoints/all100 \
        --crop C:/signbridge-data/keypoints/motion_db_handcrop \
        --motion-segments C:/signbridge-data/manifests/motion_db_segments.csv \
        --ref-segments C:/signbridge-data/manifests/train_eval_segments.csv \
        --out C:/signbridge-data/review/ref_fill/hide_test.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ref_fill as rf

LENGTHS = (1, 3, 5, 9, 15)  # 가려 볼 끊김 길이(프레임)
OPEN_MIN = 8  # 한쪽 끝만 남기는 시험을 할 최소 구간 길이


def error(base, side, hand, frames) -> np.ndarray:
    """메운 손과 원래 손의 차이. 프레임마다 점 21개 평균 거리 / 손바닥 길이."""
    true = base["hands"][side][frames, :, :2] * base["size"]
    got = hand[frames, :, :2] * base["size"]
    return np.hypot(*(got - true).transpose(2, 0, 1)).mean(axis=1) / base["palm2"]


def hide_word(gloss: str, lengths=LENGTHS) -> list[dict]:
    """단어 하나에서 가릴 수 있는 곳을 모두 가려 보고, 시험마다 한 줄씩 돌려준다."""
    base, refs = rf.load_word(gloss)
    chosen = rf.choose(refs)
    a, b = base["a"], base["b"]
    rows = []
    for s in rf.SIDES:
        valid = base["valid"][s]
        runs = [(f, last) for f, last, _ in rf.fg.runs(valid) if last >= a and f <= b]
        runs = [(max(f, a), min(last, b)) for f, last in runs]
        for length in lengths:
            for f, last in runs:
                if last - f + 1 < length + 2:
                    continue
                k = f + 1
                while k + length <= last:  # 한 프레임씩 남기며 length프레임을 가린다
                    frames = np.arange(k, k + length)
                    hidden = valid.copy()
                    hidden[frames] = False
                    for name, use in (("line", False), ("ref", True)):
                        hand, method = rf.fill_side(
                            base,
                            chosen,
                            s,
                            valid=hidden,
                            max_gap=(rf.fg.MAX_GAP if use else 99),
                            use_refs=use,
                        )
                        if (method[frames] != "").all():
                            rows.append(
                                {
                                    "gloss": gloss,
                                    "side": s,
                                    "test": f"inner{length:02d}",
                                    "method": name,
                                    "kind": method[frames][0],
                                    "err": error(base, s, hand, frames).mean(),
                                }
                            )
                    k += length + 1
        if not runs:
            continue
        f, last = max(runs, key=lambda r: r[1] - r[0])
        if last - f + 1 < OPEN_MIN:
            continue
        common = {"gloss": gloss, "side": s, "method": "ref", "kind": "ref_open"}
        # 가장 긴 구간의 가운데부터 가린다 (앞쪽만 남는다)
        k = (f + last) // 2
        hidden = valid.copy()
        hidden[k:] = False
        hand, method = rf.fill_side(base, chosen, s, valid=hidden)
        frames = np.arange(k, last + 1)
        got = frames[method[frames] != ""]
        if len(got):
            rows.append(
                {
                    **common,
                    "test": "open(one end)",
                    "err": error(base, s, hand, got).mean(),
                    "cover": len(got) / len(frames),
                }
            )
            far = got[got - k >= rf.FADE]
            if len(far):
                rows.append(
                    {
                        **common,
                        "test": "open, 8+ frames away",
                        "err": error(base, s, hand, far).mean(),
                    }
                )
        # 손을 전부 가린다
        hand, method = rf.fill_side(base, chosen, s, valid=np.zeros_like(valid))
        index = np.arange(base["n"])
        frames = np.flatnonzero(valid & (index >= a) & (index <= b))
        got = frames[method[frames] != ""]
        if len(got):
            rows.append(
                {
                    **common,
                    "test": "none(no end)",
                    "err": error(base, s, hand, got).mean(),
                    "cover": len(got) / len(frames),
                }
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keypoints", type=Path, nargs="+", required=True)
    parser.add_argument("--crop", type=Path, nargs="*", default=[])
    parser.add_argument("--motion-segments", type=Path, required=True)
    parser.add_argument("--ref-segments", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="시험별 오차 CSV")
    parser.add_argument(
        "--gloss", nargs="*", help="이 단어만 (주지 않으면 모션 DB 전체)"
    )
    args = parser.parse_args(argv)

    rf.configure(args.keypoints, args.motion_segments, args.ref_segments, args.crop)
    seg = rf.segments()
    words = args.gloss or sorted(seg[seg.role == "motion_db"].gloss.unique())
    table = pd.DataFrame([row for gloss in words for row in hide_word(gloss)])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out, index=False, encoding="utf-8-sig")
    if len(table):
        summary = table.groupby(["test", "method"]).err.describe(percentiles=[0.5, 0.9])
        print(summary.round(3)[["count", "50%", "90%", "mean"]].to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
