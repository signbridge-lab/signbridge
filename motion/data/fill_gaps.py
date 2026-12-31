"""손을 잠깐 놓친 프레임의 손 키포인트를 앞뒤 프레임으로 메운다 (짧은 끊김 보간).

MediaPipe는 손이 빠르게 움직이거나 가려지면 몇 프레임 동안 손을 놓친다. 그대로 두면 모션 DB에서
아바타 손이 그 순간 사라지고, 인식 모델 입력에도 구멍이 난다. 앞뒤에 손이 잡힌 프레임이 있는
짧은 끊김만 메운다. 영상과 Parquet은 바꾸지 않는다.

메우는 방법 (30fps 기준)
1. 먼저 엉뚱한 손에 잡힌 프레임을 놓친 것으로 바꾼다. MediaPipe는 한 손을 놓치면 가끔 반대쪽 손 위에
   그 손을 또 그린다(왼손 키포인트가 오른손 위에 겹침). 손의 손목이 같은 쪽 몸(pose) 손목에서
   손바닥 길이의 MISPLACED배 넘게 떨어져 있고 반대쪽 몸 손목에 더 가까우면 그렇게 본다.
   이런 프레임을 그대로 두면 엉뚱한 위치에서 출발해 메우게 된다.
   MediaPipe 손에 맞춘 규칙이다. WiLoR로 뽑은 손(`motion/extract_wilor`)은 겹쳐 그리는 버릇이 없고
   두 손을 모으거나 엇갈리는 수어에서 맞게 잡힌 손이 이 조건에 걸리므로, `--keep-misplaced`
   (`fill_video(drop_misplaced=False)`)로 이 단계를 끈다.
2. 손이 잡힌 프레임 사이에 끼어 있고, 그 앞뒤 프레임 사이 시간이 MAX_GAP_MS 이하인 끊김만 메운다.
   30fps에서는 9프레임까지다. 프레임 수가 아니라 시간으로 재므로 fps가 낮거나 프레임이 건너뛴 영상에서도
   같은 길이까지만 메운다. 영상 맨 앞·맨 뒤의 끊김(한쪽에만 손이 있음)과 더 긴 끊김은 그대로 둔다.
3. 점 21개를 앞뒤 프레임 사이에서 시간(`time_ms`)에 비례해 직선으로 잇는다.
4. 끊김이 ANCHOR_FROM 프레임 이상이면 손 위치가 몸(pose)의 손목을 따라가게 한다. 손은 놓쳐도 몸의
   손목은 계속 잡히므로, 그 손목이 직선에서 벗어난 만큼 손 전체를 옮긴다(x, y만. 손의 z는 손목 기준
   값이라 직선 그대로). 짧은 끊김에서는 몸의 손목이 떨리는 만큼 오히려 손해라 직선만 쓴다.
   몸의 손목이 없는 끊김도 직선으로만 잇는다.
5. 표에 3D 손(`left_hand_world`·`right_hand_world`)이 있으면 같은 프레임을 지우고 같은 끊김을 직선으로
   잇는다. 3D 손은 손 가운데가 기준인 값이라 몸의 손목을 따라가게 하지 않는다.

`fill_video`가 메운 배열을 돌려준다(모션 DB 적재와 학습 데이터 만들기에서 부른다). `long_gaps`는
손을 든 채로 메우지 못하고 남은 끊김을 알려 준다(클립을 만들 때 알림으로 쓴다). 이 스크립트를
실행하면 영상마다 몇 프레임을 메웠고 무엇이 남았는지 CSV로 적는다. `--segments`(trim_segments.py의
결과)를 주면 그 목록의 영상만, 수어 구간 안에서 센다. 메우기는 영상 전체에서 먼저 하고 구간을 자른다.

눈으로 확인할 영상에는 `flags`를 붙인다.
- long_gap: 수어 구간 안에, 손을 든 채로 MAX_GAP_MS보다 길게 놓친 끊김이 남아 있다

사용법 (레포 루트에서):
    python motion/data/fill_gaps.py C:/signbridge-data/keypoints/all100 \
        --segments C:/signbridge-data/manifests/motion_db_segments.csv \
        --out C:/signbridge-data/manifests/motion_db_gaps.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from trim_segments import DROP_RATIO, POSE_VALUES, find_keypoints, read_csv, wrist_drop

HAND_VALUES = 21 * 3  # 점 21개 x (x, y, z)
SIDES = ("left", "right")  # wrist_drop의 열 순서와 같다
POSE_WRIST = {"left": 15, "right": 16}

# 손이 잡힌 앞뒤 프레임 사이가 이 시간(ms) 이하인 끊김만 메운다. 30fps에서 9프레임을 놓치면 앞뒤 사이가
# 333ms, 10프레임이면 367ms라 그 사이 값이다(놓친 시간으로는 0.3초). 프레임 수로 재면 fps가 낮은
# 영상에서 0.7초 넘는 끊김까지 메워져서 시간으로 잰다.
MAX_GAP_MS = 350.0
# 시각이 같거나 거꾸로 적힌 표는 30fps로 보고 프레임 수로 잰다
FALLBACK_FRAME_MS = 1000.0 / 30
# 이 프레임 수 이상의 끊김은 몸의 손목을 따라가게 한다. 잡힌 손을 일부러 가리고 맞혀 본 시험에서
# 3프레임까지는 직선이 같거나 낫고, 5프레임부터는 손목을 따라가는 쪽이 나았다.
ANCHOR_FROM = 4
# 손의 손목이 같은 쪽 몸 손목에서 손바닥 길이(손목~가운뎃손가락 뿌리)의 이 배수 넘게 떨어져 있고
# 반대쪽 몸 손목에 더 가까우면 엉뚱한 손에 잡힌 것으로 본다. 모션 DB 영상에서 이 조건에 걸린
# 프레임은 거의 모두 반대쪽 손 위에 겹쳐 그려진 것이었고, 멀기만 한 프레임은 제대로 잡힌 손이었다.
MISPLACED = 1.0

FIELDS = [
    "gloss",
    "dataset",
    "video_id",
    "frames",
    "start_frame",
    "end_frame",
    "left_hand_frames",
    "right_hand_frames",
    "left_filled",
    "right_filled",
    "dropped",
    "gaps_filled",
    "longest_filled",
    "longest_filled_ms",
    "long_gaps",
    "longest_left",
    "longest_left_ms",
    "down_gaps",
    "edge_missing",
    "flags",
]
KEYPOINT_COLUMNS = [
    "time_ms",
    "pose",
    "left_hand",
    "right_hand",
    "width",
    "height",
]


def to_array(column, values: int) -> np.ndarray:
    """리스트 열을 (프레임, values) 배열로 바꾼다. 빈 리스트(인식 실패)는 NaN 줄이 된다."""
    out = np.full((len(column), values), np.nan)
    for i, v in enumerate(column):
        if len(v) == values:
            out[i] = v
    return out


def runs(mask) -> list[tuple[int, int, str]]:
    """True인 프레임을 이어진 덩어리로 묶는다. 덩어리마다 (첫 프레임, 끝 프레임, 종류).

    종류: inner(앞뒤가 False), lead(맨 앞부터), trail(맨 끝까지), all(전부 True).
    """
    mask = np.asarray(mask, bool)
    n = len(mask)
    out = []
    i = 0
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and mask[j + 1]:
            j += 1
        if i == 0 and j == n - 1:
            kind = "all"
        elif i == 0:
            kind = "lead"
        elif j == n - 1:
            kind = "trail"
        else:
            kind = "inner"
        out.append((i, j, kind))
        i = j + 1
    return out


def gap_ms(time_ms, before: int, after: int) -> float:
    """손이 잡힌 앞 프레임(before)과 뒤 프레임(after) 사이의 시간(ms).

    시각이 같거나 거꾸로면 30fps로 보고 프레임 수로 계산한다.
    """
    span = float(time_ms[after]) - float(time_ms[before])
    return span if span > 0 else (after - before) * FALLBACK_FRAME_MS


def fill_hand(
    hand,
    time_ms,
    wrist_xy=None,
    max_gap_ms: float = MAX_GAP_MS,
    anchor_from: int = ANCHOR_FROM,
) -> tuple[np.ndarray, np.ndarray]:
    """한 손의 짧은 끊김을 메운다.

    hand: (프레임, 63), 놓친 프레임은 NaN. wrist_xy: (프레임, 2) 몸의 손목 화면 좌표, 없으면 None.
    끊김 앞뒤의 잡힌 프레임 사이가 max_gap_ms보다 길면 메우지 않는다.
    돌려주는 값: (메운 배열, 메운 프레임 표시). 메우지 않은 끊김은 NaN으로 남는다.
    """
    hand = np.array(hand, float)
    time_ms = np.asarray(time_ms, float)
    wrist = None if wrist_xy is None else np.asarray(wrist_xy, float)
    filled = np.zeros(len(hand), bool)
    for first, last, kind in runs(np.isnan(hand[:, 0])):
        length = last - first + 1
        a, b = first - 1, last + 1
        if kind != "inner" or gap_ms(time_ms, a, b) > max_gap_ms:
            continue
        gap = np.arange(first, last + 1)
        span = time_ms[b] - time_ms[a]
        # 시각이 같거나 거꾸로면 프레임 번호로 나눈다
        w = (time_ms[gap] - time_ms[a]) / span if span > 0 else (gap - a) / (b - a)
        w = w[:, None]
        points = ((1 - w) * hand[a] + w * hand[b]).reshape(length, 21, 3)
        if (
            wrist is not None
            and length >= anchor_from
            and not np.isnan(wrist[a : b + 1]).any()
        ):
            straight = (1 - w) * wrist[a] + w * wrist[b]
            points[:, :, :2] += (wrist[gap] - straight)[:, None, :]
        hand[gap] = points.reshape(length, HAND_VALUES)
        filled[gap] = True
    return hand, filled


def pose_wrists(pose) -> dict[str, np.ndarray]:
    """몸의 손목 화면 좌표. {"left": (프레임, 2), "right": (프레임, 2)}, 몸이 안 잡힌 프레임은 NaN."""
    points = to_array(pose, POSE_VALUES).reshape(len(pose), 33, 4)
    return {side: points[:, i, :2] for side, i in POSE_WRIST.items()}


def misplaced(
    hands: dict[str, np.ndarray],
    wrists: dict[str, np.ndarray],
    width: float,
    height: float,
    ratio: float = MISPLACED,
) -> dict[str, np.ndarray]:
    """엉뚱한 손에 잡힌 프레임을 찾는다. {"left": (프레임,) 표시, "right": ...}.

    hands: 손마다 (프레임, 63), wrists: 손마다 몸의 손목 (프레임, 2). 화면 좌표는 픽셀로 바꿔서 잰다.
    손바닥 길이는 그 영상에서 잡힌 두 손의 중앙값을 쓴다. 몸이 안 잡힌 프레임은 판단하지 않는다.
    """
    size = np.array([width, height], float)
    points = {s: hands[s].reshape(len(hands[s]), 21, 3)[:, :, :2] * size for s in SIDES}
    palms = np.concatenate(
        [np.hypot(*(points[s][:, 9] - points[s][:, 0]).T) for s in SIDES]
    )
    out = {s: np.zeros(len(hands[s]), bool) for s in SIDES}
    if np.isnan(palms).all():
        return out
    palm = np.nanmedian(palms)
    for side, other in (SIDES, SIDES[::-1]):
        own = np.hypot(*(points[side][:, 0] - wrists[side] * size).T)
        away = np.hypot(*(points[side][:, 0] - wrists[other] * size).T)
        with np.errstate(invalid="ignore"):  # NaN 비교는 False
            out[side] = (own > ratio * palm) & (away < own)
    return out


def fill_video(
    d: pd.DataFrame,
    max_gap_ms: float = MAX_GAP_MS,
    anchor_from: int = ANCHOR_FROM,
    drop_misplaced: bool = True,
) -> dict[str, np.ndarray]:
    """영상 하나(키포인트 표)의 두 손에서 엉뚱하게 잡힌 프레임을 지우고 짧은 끊김을 메운다.

    돌려주는 값: left_hand·right_hand는 (프레임, 63) 배열(손이 없는 프레임은 NaN),
    left_filled·right_filled는 메운 프레임, left_dropped·right_dropped는 지운 프레임 표시.
    지운 프레임도 짧은 끊김이면 메워져서 두 표시가 함께 True일 수 있다.
    표에 3D 손 열이 있으면 left_hand_world·right_hand_world도 같은 방법으로 메워 돌려준다.
    drop_misplaced=False면 엉뚱하게 잡힌 프레임을 찾지 않고 메우기만 한다(WiLoR 손).
    """
    wrists = pose_wrists(d["pose"])
    time_ms = d["time_ms"].to_numpy()
    hands = {side: to_array(d[f"{side}_hand"], HAND_VALUES) for side in SIDES}
    if drop_misplaced and len(d):
        wrong = misplaced(
            hands, wrists, float(d["width"].iloc[0]), float(d["height"].iloc[0])
        )
    else:
        wrong = {side: np.zeros(len(d), bool) for side in SIDES}
    out = {}
    for side in SIDES:
        hands[side][wrong[side]] = np.nan
        out[f"{side}_hand"], out[f"{side}_filled"] = fill_hand(
            hands[side], time_ms, wrists[side], max_gap_ms, anchor_from
        )
        out[f"{side}_dropped"] = wrong[side]
        world = f"{side}_hand_world"
        if world in d:
            values = to_array(d[world], HAND_VALUES)
            values[wrong[side]] = np.nan
            out[world], _ = fill_hand(values, time_ms, None, max_gap_ms, anchor_from)
    return out


def left_gaps(
    d: pd.DataFrame,
    out: dict[str, np.ndarray],
    start: int | None = None,
    end: int | None = None,
) -> list[dict]:
    """메운 뒤에도 수어 구간(start~end 프레임, 끝 포함) 안에 남은 끊김을 종류별로 돌려준다.

    out: `fill_video(d)`의 결과. 끊김마다 {"hand", "kind", "first_frame", "last_frame", "ms"}.
    kind: edge(구간 맨 앞·맨 뒤), long(손을 든 채 놓침), down(손을 내린 채 놓침).
    프레임 번호는 표의 줄 번호(구간 CSV와 같은 번호)이고, ms는 손이 잡힌 앞뒤 프레임 사이 시간이다
    (edge는 한쪽에 잡힌 프레임이 없어 None). 구간 내내 한 번도 안 잡힌 손은 넣지 않는다.
    """
    start = 0 if start is None else int(start)
    end = len(d) - 1 if end is None else int(end)
    part = slice(start, end + 1)
    # 어깨 너비를 못 재는 표(0으로 나눔)와 몸이 안 잡힌 프레임(NaN)은 손을 내린 것으로 센다
    with np.errstate(divide="ignore", invalid="ignore"):
        if len(d):
            drop = wrist_drop(
                d["pose"], float(d["width"].iloc[0]), float(d["height"].iloc[0])
            )
        else:
            drop = np.empty((0, 2))
        raised = (drop < DROP_RATIO)[part]
    time_ms = d["time_ms"].to_numpy()
    gaps = []
    for k, side in enumerate(SIDES):
        still = np.isnan(out[f"{side}_hand"][part, 0])
        for first, last, kind in runs(still):
            if kind == "all":
                continue
            gap = {
                "hand": side,
                "kind": "edge",
                "first_frame": start + first,
                "last_frame": start + last,
                "ms": None,
            }
            if kind == "inner":
                up = raised[first : last + 1, k].mean() >= 0.5
                gap["kind"] = "long" if up else "down"
                gap["ms"] = round(gap_ms(time_ms, start + first - 1, start + last + 1))
            gaps.append(gap)
    return gaps


def long_gaps(
    d: pd.DataFrame,
    out: dict[str, np.ndarray],
    start: int | None = None,
    end: int | None = None,
) -> list[dict]:
    """수어 구간 안에서 손을 든 채로 메우지 못하고 남은 끊김. 클립을 만들 때 알림으로 쓴다.

    끊김마다 {"hand", "first_frame", "last_frame", "ms"}. 한 손 수어에서 안 쓰는 손을 내린 구간과
    구간 맨 앞·맨 뒤의 끊김은 넣지 않는다.
    """
    return [
        {key: gap[key] for key in ("hand", "first_frame", "last_frame", "ms")}
        for gap in left_gaps(d, out, start, end)
        if gap["kind"] == "long"
    ]


def video_report(
    d: pd.DataFrame,
    start: int | None = None,
    end: int | None = None,
    max_gap_ms: float = MAX_GAP_MS,
    anchor_from: int = ANCHOR_FROM,
    drop_misplaced: bool = True,
) -> dict:
    """메운 결과를 수어 구간(start~end 프레임, 끝 포함) 안에서 센다. 구간을 안 주면 영상 전체."""
    out = fill_video(d, max_gap_ms, anchor_from, drop_misplaced)
    start = 0 if start is None else int(start)
    end = len(d) - 1 if end is None else int(end)
    part = slice(start, end + 1)
    time_ms = d["time_ms"].to_numpy()
    row: dict = {
        "frames": len(d),
        "start_frame": start,
        "end_frame": end,
        "dropped": 0,
        "gaps_filled": 0,
        "longest_filled": 0,
        "longest_filled_ms": 0,
        "long_gaps": 0,
        "longest_left": 0,
        "longest_left_ms": 0,
        "down_gaps": 0,
        "edge_missing": 0,
    }
    for side in SIDES:
        filled = out[f"{side}_filled"]
        still = np.isnan(out[f"{side}_hand"][part, 0])
        row[f"{side}_hand_frames"] = int((~still).sum())
        row[f"{side}_filled"] = int(filled[part].sum())
        row["dropped"] += int(out[f"{side}_dropped"][part].sum())
        for first, last, _ in runs(filled[part]):
            row["gaps_filled"] += 1
            row["longest_filled"] = max(row["longest_filled"], last - first + 1)
        # 시간은 구간에 걸친 끊김도 영상 전체에서 잰다 (메운 끊김의 앞뒤에는 늘 잡힌 프레임이 있다)
        for first, last, _ in runs(filled):
            if first <= end and last >= start:
                ms = round(gap_ms(time_ms, first - 1, last + 1))
                row["longest_filled_ms"] = max(row["longest_filled_ms"], ms)
    for gap in left_gaps(d, out, start, end):
        length = gap["last_frame"] - gap["first_frame"] + 1
        if gap["kind"] == "edge":
            row["edge_missing"] += length
        elif gap["kind"] == "long":
            row["long_gaps"] += 1
            row["longest_left"] = max(row["longest_left"], length)
            row["longest_left_ms"] = max(row["longest_left_ms"], gap["ms"])
        else:
            row["down_gaps"] += 1
    row["flags"] = "long_gap" if row["long_gaps"] else ""
    return row


def parquet_id(path: Path) -> tuple[str, str, str]:
    """<단어>/<dataset>_<video_id>.parquet에서 (단어, dataset, video_id)를 읽는다."""
    d = pd.read_parquet(path, columns=["gloss", "dataset", "video_id"]).iloc[:1]
    if len(d):
        return (
            str(d["gloss"].iloc[0]),
            str(d["dataset"].iloc[0]),
            str(d["video_id"].iloc[0]),
        )
    return path.parent.name, "", path.stem


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "keypoints",
        type=Path,
        nargs="+",
        help="<단어>/<dataset>_<video_id>.parquet 폴더. 여러 개면 앞 폴더부터 찾는다",
    )
    parser.add_argument(
        "--segments",
        type=Path,
        help="trim_segments.py가 쓴 구간 CSV. 주면 그 영상만, 구간 안에서 센다",
    )
    parser.add_argument("--out", type=Path, required=True, help="영상별 결과 CSV")
    parser.add_argument(
        "--max-gap-ms",
        type=float,
        default=MAX_GAP_MS,
        help="손이 잡힌 앞뒤 프레임 사이가 이 시간(ms) 이하인 끊김만 메운다",
    )
    parser.add_argument("--anchor-from", type=int, default=ANCHOR_FROM)
    parser.add_argument(
        "--keep-misplaced",
        action="store_true",
        help="엉뚱한 손에 잡힌 프레임을 지우지 않는다 (WiLoR로 뽑은 손)",
    )
    args = parser.parse_args(argv)

    jobs: list[tuple] = []  # (단어, dataset, video_id, 파일, 시작, 끝)
    missing = []
    if args.segments:
        for s in read_csv(args.segments):
            if s["start_frame"] == "":
                continue  # 손이 한 번도 안 잡혀 구간이 없는 영상
            path = find_keypoints(
                args.keypoints, s["gloss"], s["dataset"], s["video_id"]
            )
            if path is None:
                missing.append(f"{s['gloss']}/{s['dataset']}_{s['video_id']}")
                continue
            jobs.append(
                (
                    s["gloss"],
                    s["dataset"],
                    s["video_id"],
                    path,
                    int(s["start_frame"]),
                    int(s["end_frame"]),
                )
            )
    else:
        for folder in args.keypoints:
            for path in sorted(folder.glob("*/*.parquet")):
                jobs.append((*parquet_id(path), path, None, None))
    if missing:
        print(
            f"키포인트 파일이 없는 영상 {len(missing)}개: {missing[:5]}",
            file=sys.stderr,
        )
        return 1

    rows = []
    for gloss, dataset, video_id, path, start, end in jobs:
        d = pd.read_parquet(path, columns=KEYPOINT_COLUMNS)
        report = video_report(
            d, start, end, args.max_gap_ms, args.anchor_from, not args.keep_misplaced
        )
        rows.append(
            {"gloss": gloss, "dataset": dataset, "video_id": video_id, **report}
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    hand = sum(r["left_hand_frames"] + r["right_hand_frames"] for r in rows)
    filled = sum(r["left_filled"] + r["right_filled"] for r in rows)
    print(
        f"영상 {len(rows)}개, 메운 끊김 {sum(r['gaps_filled'] for r in rows)}개 "
        f"({filled}프레임, 손 프레임 {hand}개 중 {100 * filled / max(hand, 1):.1f}%) -> {args.out}"
    )
    flagged = [r for r in rows if r["flags"]]
    print(
        f"엉뚱한 손에 잡혀 지운 프레임 {sum(r['dropped'] for r in rows)}개, "
        f"긴 끊김이 남은 영상(long_gap) {len(flagged)}개, "
        f"손을 내린 채 놓친 끊김 {sum(r['down_gaps'] for r in rows)}개"
    )
    print(
        f"메운 끊김 중 가장 긴 것 {max((r['longest_filled_ms'] for r in rows), default=0)}ms, "
        f"남은 끊김 중 가장 긴 것 {max((r['longest_left_ms'] for r in rows), default=0)}ms "
        f"(기준 {args.max_gap_ms:g}ms)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
