"""키포인트 Parquet에서 영상마다 수어 구간(시작·끝 프레임)을 정한다. 영상과 Parquet은 바꾸지 않는다.

영상 앞뒤에는 손을 내리고 쉬는 구간과 팔을 올리고 내리는 구간이 있다. 모션 DB에서 단어 동작을
이어 붙이거나 인식 모델을 학습할 때 그 구간을 빼려고, 영상마다 쓸 구간만 CSV로 적어 둔다.

구간 정하기 (30fps 기준)
1. 프레임마다 "수어 중"인지 본다. 손이 잡혔고(`left_missing`/`right_missing`이 False), 그 손의 손목이
   기준선보다 위에 있으면 수어 중이다. 한 손만 그래도 수어 중이다.
2. 기준선은 어깨에서 어깨 너비의 DROP_RATIO배 아래다. 골반은 화면 밖인 영상이 많아서 쓰지 않는다.
   어깨 높이와 어깨 너비는 영상 전체의 중앙값을 쓰고, 화면 좌표(0~1)는 픽셀로 바꿔서 잰다
   (가로와 세로의 1이 서로 다른 길이라서).
3. 처음 수어 중인 프레임 ~ 마지막으로 수어 중인 프레임이 구간이다. 그 사이에 손이 잠깐 내려가거나
   놓친 프레임은 빼지 않는다. 어깨보다 위에 있는 손도 그대로 둔다.
   다만 수어 중이 아닌 프레임이 REST_GAP개 넘게 이어지면(손을 들었다 내리고 다시 든 영상) 거기서
   나누고, 수어 중인 프레임이 가장 많은 덩어리만 쓴다.
4. 동작이 잘리지 않게 앞뒤로 MARGIN 프레임을 더 남긴다. 이 여유 프레임에는 손이 안 잡혀 있을 수 있다.

눈으로 확인할 영상에는 `flags`를 붙인다.
- rest_gap: 중간에 오래 쉬어서 덩어리가 둘 이상으로 나뉘었다. 고른 덩어리가 맞는지 본다
- short: 여유를 뺀 구간이 SHORT_FRAMES 프레임보다 짧다
- barely_cut: 영상의 BARELY_CUT 넘게 남았다 (거의 안 잘림)
- no_raise: 손은 잡혔는데 기준선 위로 올라온 적이 없다. 손이 처음~마지막으로 잡힌 구간을 쓴다
- no_hand: 손이 한 번도 안 잡혔다. 구간을 비워 둔다

`--overrides`로 준 CSV(gloss, dataset, video_id, start_ms, end_ms, reason)에 있는 영상은
계산한 구간 대신 거기 적힌 구간을 쓴다(method=manual).

사용법 (레포 루트에서):
    python motion/data/trim_segments.py C:/signbridge-data/keypoints/all100 \
        --manifest C:/signbridge-data/manifests/all100_clean.csv --role motion_db \
        --overrides motion/data/trim_overrides.csv \
        --out C:/signbridge-data/manifests/motion_db_segments.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

L_SHOULDER, R_SHOULDER, L_WRIST, R_WRIST = 11, 12, 15, 16
POSE_VALUES = 33 * 4  # 점 33개 x (x, y, z, visibility)

# 기준선: 어깨에서 어깨 너비의 몇 배 아래인지. 골반이 보이는 WLASL 영상 59개에서
# "어깨~골반의 0.8 지점"으로 자른 결과와 가장 비슷한 값이다 (어깨~골반은 어깨 너비의 약 1.4배).
DROP_RATIO = 1.1
MARGIN = 3  # 앞뒤로 남기는 프레임 (0.1초)
REST_GAP = 10  # 수어 중이 아닌 프레임이 이만큼 넘게 이어지면 덩어리를 나눈다 (0.33초)
SHORT_FRAMES = 15  # 여유를 뺀 구간이 이보다 짧으면 확인 대상 (0.5초)
BARELY_CUT = 0.9  # 영상의 이 비율 넘게 남으면 확인 대상

FIELDS = [
    "gloss",
    "dataset",
    "video_id",
    "role",
    "frames",
    "start_frame",
    "end_frame",
    "start_ms",
    "end_ms",
    "kept_frames",
    "method",
    "flags",
]
KEYPOINT_COLUMNS = [
    "time_ms",
    "pose",
    "left_missing",
    "right_missing",
    "width",
    "height",
]


def wrist_drop(pose, width: float, height: float) -> np.ndarray:
    """프레임마다 [왼손목, 오른손목]이 어깨에서 어깨 너비의 몇 배 아래에 있는지 잰다.

    0이면 어깨 높이, 음수면 어깨보다 위다. 몸이 안 잡힌 프레임은 NaN이다.
    """
    rows = [
        np.asarray(p, float) if len(p) == POSE_VALUES else np.full(POSE_VALUES, np.nan)
        for p in pose
    ]
    if not rows:
        return np.empty((0, 2))
    points = np.stack(rows).reshape(len(rows), 33, 4)
    x, y = points[..., 0] * width, points[..., 1] * height
    if np.isnan(y[:, L_SHOULDER]).all():
        return np.full((len(rows), 2), np.nan)
    shoulder_y = np.nanmedian((y[:, L_SHOULDER] + y[:, R_SHOULDER]) / 2)
    shoulder_width = np.nanmedian(
        np.hypot(
            x[:, L_SHOULDER] - x[:, R_SHOULDER], y[:, L_SHOULDER] - y[:, R_SHOULDER]
        )
    )
    return (y[:, [L_WRIST, R_WRIST]] - shoulder_y) / shoulder_width


def split_pieces(signing, rest_gap: int = REST_GAP) -> list[tuple[int, int, int]]:
    """수어 중인 프레임을 덩어리로 묶는다. rest_gap보다 길게 쉬면 다른 덩어리다.

    덩어리마다 (첫 프레임, 끝 프레임, 수어 중인 프레임 수).
    """
    pieces: list[tuple[int, int, int]] = []
    for index in np.flatnonzero(signing):
        i = int(index)
        if pieces and i - pieces[-1][1] - 1 <= rest_gap:
            pieces[-1] = (pieces[-1][0], i, pieces[-1][2] + 1)
        else:
            pieces.append((i, i, 1))
    return pieces


def find_segment(
    left_missing, right_missing, drop, ratio: float = DROP_RATIO, margin: int = MARGIN
) -> dict:
    """수어 구간을 찾는다. start_frame·end_frame은 여유를 더한 값이고 끝 프레임도 구간에 들어간다."""
    detected = ~np.stack(
        [np.asarray(left_missing, bool), np.asarray(right_missing, bool)], axis=1
    )
    frames = len(detected)
    seg = {
        "frames": frames,
        "start_frame": None,
        "end_frame": None,
        "core_frames": 0,
        "pieces": 0,
        "method": "none",
    }
    if not detected.any():
        return seg
    with np.errstate(invalid="ignore"):
        raised = np.asarray(drop, float) < ratio  # NaN은 False
    signing = (detected & raised).any(axis=1)
    seg["method"] = "auto"
    if not signing.any():
        signing = detected.any(axis=1)
        seg["method"] = "hand_span"
    pieces = split_pieces(signing)
    first, last, _ = max(pieces, key=lambda p: p[2])  # 같으면 앞 덩어리
    seg["pieces"] = len(pieces)
    seg["core_frames"] = last - first + 1
    seg["start_frame"] = max(0, first - margin)
    seg["end_frame"] = min(frames - 1, last + margin)
    return seg


def frames_for_ms(time_ms, start_ms: int, end_ms: int) -> tuple[int, int] | None:
    """start_ms 이상 end_ms 이하인 프레임의 처음과 끝 번호. 없으면 None."""
    t = np.asarray(time_ms)
    idx = np.flatnonzero((t >= start_ms) & (t <= end_ms))
    if len(idx) == 0:
        return None
    return int(idx[0]), int(idx[-1])


def segment_flags(seg: dict) -> list[str]:
    if seg["method"] == "none":
        return ["no_hand"]
    if seg["method"] == "manual":
        return []
    flags = []
    if seg["method"] == "hand_span":
        flags.append("no_raise")
    if seg["pieces"] > 1:
        flags.append("rest_gap")
    if seg["core_frames"] < SHORT_FRAMES:
        flags.append("short")
    kept = seg["end_frame"] - seg["start_frame"] + 1
    if kept > BARELY_CUT * seg["frames"]:
        flags.append("barely_cut")
    return flags


def video_segment(
    path: Path,
    override: dict | None = None,
    ratio: float = DROP_RATIO,
    margin: int = MARGIN,
) -> dict:
    """영상 하나의 구간 행(FIELDS에서 gloss·dataset·video_id·role을 뺀 열)을 만든다."""
    d = pd.read_parquet(path, columns=KEYPOINT_COLUMNS)
    width, height = (
        (float(d["width"].iloc[0]), float(d["height"].iloc[0])) if len(d) else (1, 1)
    )
    seg = find_segment(
        d["left_missing"],
        d["right_missing"],
        wrist_drop(d["pose"], width, height),
        ratio,
        margin,
    )
    if override:
        span = frames_for_ms(
            d["time_ms"], int(override["start_ms"]), int(override["end_ms"])
        )
        if span is None:
            raise ValueError(f"{path.name}: 직접 지정한 구간에 프레임이 없다")
        seg["start_frame"], seg["end_frame"] = span
        seg["method"] = "manual"
    row = {
        "frames": seg["frames"],
        "start_frame": "",
        "end_frame": "",
        "start_ms": "",
        "end_ms": "",
        "kept_frames": 0,
        "method": seg["method"],
        "flags": " ".join(segment_flags(seg)),
    }
    if seg["start_frame"] is not None:
        start, end = seg["start_frame"], seg["end_frame"]
        row.update(
            start_frame=start,
            end_frame=end,
            start_ms=int(d["time_ms"].iloc[start]),
            end_ms=int(d["time_ms"].iloc[end]),
            kept_frames=end - start + 1,
        )
    return row


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def find_keypoints(dirs: list[Path], gloss: str, dataset: str, video_id: str):
    for folder in dirs:
        path = folder / gloss / f"{dataset}_{video_id}.parquet"
        if path.exists():
            return path
    return None


def unknown_overrides(overrides: dict, videos: list[dict]) -> list[str]:
    """직접 지정한 구간 중 영상 목록(role로 거르기 전)에 없는 것을 `dataset/video_id`로 돌려준다."""
    known = {(v["dataset"], v["video_id"]) for v in videos}
    return sorted(
        f"{dataset}/{video_id}" for dataset, video_id in set(overrides) - known
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "keypoints",
        type=Path,
        nargs="+",
        help="<단어>/<dataset>_<video_id>.parquet 폴더. 여러 개면 앞 폴더부터 찾는다",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="영상 목록 CSV (gloss, dataset, video_id, role). role은 이 목록 값을 쓴다",
    )
    parser.add_argument("--role", help="이 role인 영상만 (motion_db 또는 train_eval)")
    parser.add_argument("--overrides", type=Path, help="직접 지정한 구간 CSV")
    parser.add_argument("--out", type=Path, required=True, help="영상별 구간 CSV")
    parser.add_argument("--ratio", type=float, default=DROP_RATIO)
    parser.add_argument("--margin", type=int, default=MARGIN)
    args = parser.parse_args(argv)

    listed = read_csv(args.manifest)
    videos = [v for v in listed if not args.role or v["role"] == args.role]
    overrides = {}
    if args.overrides:
        overrides = {(o["dataset"], o["video_id"]): o for o in read_csv(args.overrides)}
    unknown = unknown_overrides(overrides, listed)
    if unknown:
        # 영상 ID를 잘못 적으면 알림 없이 자동 계산값이 쓰이므로 알려 준다 (멈추지는 않는다)
        print(
            f"경고: 영상 목록에 없는 직접 지정 구간 {len(unknown)}개 "
            f"(적용되지 않음): {', '.join(unknown)}",
            file=sys.stderr,
        )

    rows, missing = [], []
    for v in videos:
        path = find_keypoints(args.keypoints, v["gloss"], v["dataset"], v["video_id"])
        if path is None:
            missing.append(f"{v['gloss']}/{v['dataset']}_{v['video_id']}")
            continue
        seg = video_segment(
            path,
            overrides.get((v["dataset"], v["video_id"])),
            args.ratio,
            args.margin,
        )
        rows.append({**{k: v[k] for k in FIELDS[:4]}, **seg})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    flagged = Counter(flag for r in rows for flag in r["flags"].split())
    manual = sum(r["method"] == "manual" for r in rows)
    print(f"영상 {len(rows)}개 (직접 지정 {manual}개) -> {args.out}")
    print("확인할 영상:", dict(flagged) if flagged else "없음")
    if missing:
        print(f"키포인트가 없는 영상 {len(missing)}개: {', '.join(missing[:5])} ...")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
