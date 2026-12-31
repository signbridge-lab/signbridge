"""모션 DB 영상의 키포인트 Parquet을 수어 구간만 잘라 워커가 읽는 클립 폴더로 만든다.

워커 이미지에 MediaPipe·Spark·pandas를 넣지 않으려고 미리 한 번 돌려 둔다.
보간이나 좌표 규칙이 바뀌면 이 스크립트를 다시 돌려 클립만 바꾼다(영상에서 다시 뽑지 않는다).

영상마다 하는 일 (순서대로)
1. 손을 잠깐 놓친 프레임을 메운다 (`motion/data/fill_gaps.py`의 `fill_video`). 영상 전체에서 먼저 한다.
   손을 든 채 0.35초 넘게 놓친 끊김은 메우지 않고, 어느 단어의 어느 손이 몇 ms 끊겼는지 알린다.
   클립은 그대로 만든다(그 구간은 손이 비어 있다).
   WiLoR로 뽑은 손이면 `--keep-misplaced`를 준다(엉뚱한 손에 잡힌 프레임을 지우는 규칙은 MediaPipe 손용이다).
2. 수어 구간만 자른다.
3. 초당 30프레임, 일정한 간격으로 맞춘다. `sign.motion`에는 fps와 프레임 번호만 있어서, 받는 쪽이
   fps만 보고 재생해도 원래 빠르기가 되게 한다. 추출할 때 중복 프레임을 빼서 번호가 건너뛴 영상,
   프레임 간격이 고르지 않은 영상, fps가 다른 영상이 모두 여기서 맞춰진다.
4. 어깨 기준 좌표(`shoulder-v1`)로 바꾼다 (`transform.py`의 `to_shoulder`). 자른 클립 하나를 단위로
   계산한다. `--coords mediapipe-raw`를 주면 바꾸지 않고 MediaPipe 값 그대로 둔다.

입력
- manifest CSV(`build_manifest.py` 결과)에서 role=motion_db인 줄 (gloss, dataset, video_id)
- 키포인트 폴더: `<폴더>/<GLOSS>/<dataset>_<video_id>.parquet` (`spark/extract_keypoints.py` 결과)
- 구간 CSV(`trim_segments.py` 결과, 선택): start_frame·end_frame은 frame 순으로 세운 줄 번호이고
  끝 줄도 구간에 들어간다. 주지 않거나 그 영상이 없으면 영상 전체를 쓴다.

출력 (`clips.py` 머리말 참고): `<out>/index.json`, `<out>/<GLOSS>.npz`
index.json의 `coords`에 클립의 값이 어느 좌표인지 적는다. 워커는 이 이름을 그대로 내보낸다.
index.json에는 클립마다 영상 크기(width, height), 원래 fps(src_fps), 맞추기 전 프레임 수(src_frames), 메운 손 프레임 수(filled),
엉뚱한 손에 잡혀 지운 프레임 수(dropped), 메우지 못한 긴 끊김(long_gaps: 손, 원본 줄 번호, 끊긴 시간 ms)을
함께 적는다.

결과 폴더는 ASL Citizen에서 나온 값이다. 레포·공개 링크에 올리지 않는다.

사용법 (레포 루트에서):
    python -m motion.worker.build_pack \
        --manifest C:/signbridge-data/manifests/all100_clean.csv \
        --keypoints C:/signbridge-data/keypoints/all100 \
        --segments C:/signbridge-data/manifests/motion_db_segments.csv \
        --out C:/signbridge-data/motion_pack
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import sys
from pathlib import Path

import numpy as np

from motion.worker.clips import FIELDS, INDEX_NAME
from motion.worker.transform import RAW, SHOULDER, VERSIONS, CannotConvert, to_shoulder

TARGET_FPS = 30
# 30fps 격자의 시각에서 이 시간(ms) 안에 원래 프레임이 있으면 그 프레임을 그대로 쓴다.
# 그보다 멀면(프레임이 건너뛴 자리 등) 앞뒤 프레임을 시간 비율로 섞는다.
SNAP_MS = 8.0
HAND_FIELDS = ("left_hand", "right_hand", "left_hand_world", "right_hand_world")
HAND_NAMES = {"left": "왼손", "right": "오른손"}


def stack(column, width: int) -> np.ndarray:
    """프레임별 값 목록을 (프레임 수, width) 배열로 쌓는다. 비어 있는 프레임은 NaN 줄."""
    out = np.full((len(column), width), np.nan)
    for i, values in enumerate(column):
        if values is not None and len(values) == width:
            out[i] = values
    return out


def frame_times(table) -> np.ndarray:
    """프레임별 시각(ms). `time_ms`가 없거나 뒤로 가는 표는 frame 번호와 fps로 계산한다."""
    if "time_ms" in table:
        times = table["time_ms"].to_numpy(dtype=float)
        if len(times) < 2 or (np.diff(times) > 0).all():
            return times
    return table["frame"].to_numpy(dtype=float) * 1000.0 / float(table["fps"].iloc[0])


def to_even_fps(
    arrays: dict[str, np.ndarray], times_ms, fps: float = TARGET_FPS
) -> dict[str, np.ndarray]:
    """시각이 고르지 않은 프레임들을 fps에 맞는 일정한 간격으로 다시 만든다.

    arrays: {필드: (프레임, 값)} 배열, times_ms: 프레임별 시각(커지는 순서).
    새 프레임의 시각에서 SNAP_MS 안에 원래 프레임이 있으면 그 프레임을 그대로 쓰고, 없으면 앞뒤 프레임을
    시간 비율로 섞는다. 앞뒤 중 한쪽에 값이 없는(NaN) 필드는 가까운 쪽 프레임을 그대로 쓴다.
    """
    times = np.asarray(times_ms, float)
    if len(times) < 2:
        return arrays
    step = 1000.0 / fps
    count = round(float(times[-1] - times[0]) / step) + 1
    wanted = np.minimum(times[0] + np.arange(count) * step, times[-1])
    after = np.clip(np.searchsorted(times, wanted), 1, len(times) - 1)
    before = after - 1
    weight = (wanted - times[before]) / (times[after] - times[before])
    nearest = np.where(weight < 0.5, before, after)
    exact = np.abs(times[nearest] - wanted) <= SNAP_MS
    out = {}
    for name, values in arrays.items():
        mixed = (1 - weight[:, None]) * values[before] + weight[:, None] * values[after]
        keep = exact | np.isnan(mixed).any(axis=1)
        mixed[keep] = values[nearest[keep]]
        out[name] = mixed
    return out


def cut_clip(
    table, start: int | None, end: int | None, fill=None, long_gaps=None
) -> tuple[dict[str, np.ndarray], dict]:
    """영상 하나의 키포인트 표(DataFrame)를 메우고, 구간만 자르고, 30fps 일정 간격으로 맞춘다.

    fill: `fill_gaps.fill_video` (주지 않으면 메우지 않는다).
    long_gaps: `fill_gaps.long_gaps` (주면 메우지 못한 긴 끊김을 기록에 넣는다).
    돌려주는 값: (필드별 배열, 기록). 기록은 src_fps, src_frames, 표에 있으면 width와 height,
    메웠을 때의 filled, dropped, long_gaps.
    """
    table = table.sort_values("frame")
    arrays = {
        name: stack(table[name].tolist(), width) for name, width in FIELDS.items()
    }
    part = slice(None)
    if start is not None and end is not None:
        part = slice(start, end + 1)
    info: dict = {"src_fps": round(float(table["fps"].iloc[0]), 3)}
    if "width" in table and "height" in table:
        # 어깨 기준 좌표로 바꿀 때 화면 값을 픽셀로 바꾸는 데 쓴다
        info["width"] = int(table["width"].iloc[0])
        info["height"] = int(table["height"].iloc[0])
    if fill is not None:
        result = fill(table)
        for name in HAND_FIELDS:
            if name in result:
                arrays[name] = result[name]
        for key in ("filled", "dropped"):
            info[key] = int(
                sum(result[f"{side}_{key}"][part].sum() for side in ("left", "right"))
            )
        if long_gaps is not None:
            info["long_gaps"] = long_gaps(table, result, start, end)
    arrays = {name: values[part] for name, values in arrays.items()}
    info["src_frames"] = len(arrays["pose"])
    return to_even_fps(arrays, frame_times(table)[part]), info


def write_pack(
    out_dir: Path,
    clips: dict[str, dict[str, np.ndarray]],
    notes: dict | None = None,
    coords: str = RAW,
):
    """클립 폴더를 쓴다. clips = {글로스: {필드: 배열}}. 테스트의 가짜 클립도 이 함수로 만든다.

    coords: clips의 값이 어느 좌표인지. 여기서 바꾸지는 않고 index.json에 적기만 한다.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    index = {"fps": TARGET_FPS, "coords": coords, "clips": {}}
    for gloss, arrays in sorted(clips.items()):
        np.savez_compressed(out_dir / f"{gloss}.npz", **arrays)
        index["clips"][gloss] = {
            "file": f"{gloss}.npz",
            "frames": len(arrays["pose"]),
            **(notes or {}).get(gloss, {}),
        }
    text = json.dumps(index, ensure_ascii=False, indent=1)
    (out_dir / INDEX_NAME).write_text(text, encoding="utf-8")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(argv=None) -> int:
    import pandas as pd  # 워커는 이 스크립트를 부르지 않으므로 여기서만 쓴다

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--keypoints", type=Path, required=True)
    parser.add_argument("--segments", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--no-fill", action="store_true", help="손을 놓친 프레임을 메우지 않는다"
    )
    parser.add_argument(
        "--keep-misplaced",
        action="store_true",
        help="메울 때 엉뚱한 손에 잡힌 프레임을 지우지 않는다 (WiLoR로 뽑은 손)",
    )
    parser.add_argument(
        "--coords",
        choices=list(VERSIONS),
        default=SHOULDER,
        help="클립에 넣을 좌표. shoulder-v1(기본)은 양 어깨의 가운데가 0, 어깨 너비가 1. mediapipe-raw는 MediaPipe 값 그대로",
    )
    args = parser.parse_args(argv)

    fill = long_gaps = None
    if not args.no_fill:
        # 메우는 코드는 motion/data의 스크립트라 그 폴더를 경로에 넣고 불러온다
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))
        import fill_gaps

        fill = functools.partial(
            fill_gaps.fill_video, drop_misplaced=not args.keep_misplaced
        )
        long_gaps = fill_gaps.long_gaps

    segments = {}
    for row in read_csv(args.segments) if args.segments else []:
        if row["start_frame"] != "":
            key = (row["dataset"], row["video_id"])
            segments[key] = (int(row["start_frame"]), int(row["end_frame"]))

    clips, notes, problems = {}, {}, []
    for row in read_csv(args.manifest):
        if row["role"] != "motion_db":
            continue
        gloss, dataset, video_id = row["gloss"], row["dataset"], row["video_id"]
        path = args.keypoints / gloss / f"{dataset}_{video_id}.parquet"
        if not path.exists():
            problems.append(f"{gloss}: 키포인트 파일 없음 ({path.name})")
            continue
        start, end = segments.get((dataset, video_id), (None, None))
        arrays, info = cut_clip(pd.read_parquet(path), start, end, fill, long_gaps)
        if args.coords == SHOULDER:
            if "width" not in info:
                problems.append(f"{gloss}: 영상 크기가 없어 어깨 기준으로 못 바꿈")
                continue
            try:
                arrays = to_shoulder(arrays, info["width"], info["height"])
            except CannotConvert as error:
                problems.append(f"{gloss}: {error}")
                continue
        clips[gloss] = arrays
        notes[gloss] = {
            "dataset": dataset,
            "video_id": video_id,
            "trimmed": start is not None,
            **info,
        }

    write_pack(args.out, clips, notes, args.coords)
    print(f"클립 {len(clips)}개를 {args.out}에 저장 (좌표: {args.coords})")
    warned = 0
    for gloss, note in sorted(notes.items()):
        for gap in note.get("long_gaps", []):
            print(
                f"긴 끊김: {gloss} {HAND_NAMES[gap['hand']]} {gap['ms']}ms "
                f"(프레임 {gap['first_frame']}~{gap['last_frame']}), 메우지 않음",
                file=sys.stderr,
            )
        warned += bool(note.get("long_gaps"))
    if warned:
        print(
            f"긴 끊김이 남은 클립 {warned}개 (클립은 만들었고 그 구간은 손이 비어 있음)"
        )
    for problem in problems:
        print("문제:", problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
