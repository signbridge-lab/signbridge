"""모션 DB 영상의 키포인트 Parquet을 수어 구간만 잘라 워커가 읽는 클립 폴더로 만든다.

워커 이미지에 MediaPipe·Spark·pandas를 넣지 않으려고 미리 한 번 돌려 둔다.
보간이나 좌표 규칙이 바뀌면 이 스크립트를 다시 돌려 클립만 바꾼다.

입력
- manifest CSV(`build_manifest.py` 결과)에서 role=motion_db인 줄 (gloss, dataset, video_id)
- 키포인트 폴더: `<폴더>/<GLOSS>/<dataset>_<video_id>.parquet` (`spark/extract_keypoints.py` 결과)
- 구간 CSV(`trim_segments.py` 결과, 선택): start_frame·end_frame은 frame 순으로 세운 줄 번호이고
  끝 줄도 구간에 들어간다. 주지 않거나 그 영상이 없으면 영상 전체를 쓴다.

출력 (`clips.py` 머리말 참고): `<out>/index.json`, `<out>/<GLOSS>.npz`
초당 프레임 수가 30과 0.5 넘게 다른 영상은 시간 기준으로 가장 가까운 프레임을 골라 30에 맞춘다.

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
import json
import sys
from pathlib import Path

import numpy as np

from motion.worker.clips import FIELDS, INDEX_NAME

TARGET_FPS = 30
FPS_TOLERANCE = 0.5


def stack(column, width: int) -> np.ndarray:
    """프레임별 값 목록을 (프레임 수, width) 배열로 쌓는다. 비어 있는 프레임은 NaN 줄."""
    out = np.full((len(column), width), np.nan)
    for i, values in enumerate(column):
        if values is not None and len(values) == width:
            out[i] = values
    return out


def resample_rows(count: int, src_fps: float, dst_fps: float) -> np.ndarray:
    """src_fps로 찍힌 count프레임을 dst_fps로 다시 셀 때 고를 원래 줄 번호."""
    wanted = max(1, round(count * dst_fps / src_fps))
    rows = np.round(np.arange(wanted) * src_fps / dst_fps).astype(int)
    return np.clip(rows, 0, count - 1)


def cut_clip(
    table, start: int | None, end: int | None
) -> tuple[dict[str, np.ndarray], float]:
    """영상 하나의 키포인트 표(DataFrame)에서 구간만 잘라 필드별 배열과 원래 fps를 돌려준다."""
    table = table.sort_values("frame")
    if start is not None and end is not None:
        table = table.iloc[start : end + 1]
    fps = float(table["fps"].iloc[0])
    arrays = {
        name: stack(table[name].tolist(), width) for name, width in FIELDS.items()
    }
    if abs(fps - TARGET_FPS) > FPS_TOLERANCE:
        rows = resample_rows(len(table), fps, TARGET_FPS)
        arrays = {name: values[rows] for name, values in arrays.items()}
    return arrays, fps


def write_pack(
    out_dir: Path, clips: dict[str, dict[str, np.ndarray]], notes: dict | None = None
):
    """클립 폴더를 쓴다. clips = {글로스: {필드: 배열}}. 테스트의 가짜 클립도 이 함수로 만든다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    index = {"fps": TARGET_FPS, "clips": {}}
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
    args = parser.parse_args(argv)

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
        clips[gloss], fps = cut_clip(pd.read_parquet(path), start, end)
        notes[gloss] = {
            "dataset": dataset,
            "video_id": video_id,
            "src_fps": round(fps, 3),
            "trimmed": start is not None,
        }

    write_pack(args.out, clips, notes)
    print(f"클립 {len(clips)}개를 {args.out}에 저장")
    for problem in problems:
        print("문제:", problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
