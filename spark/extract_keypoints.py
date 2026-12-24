"""영상 목록(manifest)의 영상마다 MediaPipe Holistic 키포인트와 표정 수치를 뽑아 Parquet로 저장한다.

- --engine spark: Spark 로컬 모드. 목록을 DataFrame으로 읽고 mapPartitions 안에서 MediaPipe를 돌린다
  (모델 파일은 파티션마다 한 번 읽고, MediaPipe는 영상마다 새로 시작한다).
  기본 마스터는 local[코어 절반,2]: 코어를 다 쓰면 Windows에서 Python 워커 연결이 끊겨 멈춘다(#72).
- --engine single: 같은 함수를 한 프로세스에서 차례로 돌린다 (Spark와 처리 시간 비교용).
- 영상 하나당 Parquet 파일 하나: <out>/<GLOSS>/<dataset>_<video_id>.parquet
- 프레임 간격을 --target-fps(기본 30)에 맞춘다. 원본이 더 빠르면 0, 1/30, 2/30초… 목표 시각마다
  가장 가까운 원본 프레임을 하나씩 남긴다(50·100·120fps 모두 초당 30장). 원본이 30fps 이하면 전부 남긴다.
  프레임을 새로 만들거나 복사하지 않는다.
- 기록 값: fps = 실제로 남긴 속도(원본이 더 빠르면 target_fps, 아니면 원본 fps).
  time_ms = 그 프레임의 원본 영상 속 실제 시각. 재생·리샘플링은 time_ms를 기준으로 한다
  (목표 시각과 최대 원본 반 프레임 간격만큼 차이 날 수 있다).
- 긴 변이 1280px보다 큰 영상은 줄여서 넣는다(좌표는 0~1 비율이라 그대로).

프레임마다 저장하는 값 (좌표 정규화·관절 순서는 12/19~1/1에 김형준과 확정, 여기서는 MediaPipe 원본 그대로):
- pose: 33점 × (x, y, z, visibility)   화면 기준 정규화 좌표
- pose_world: 33점 × (x, y, z)          미터 단위 3D 좌표 (아바타 리타기팅용)
- left_hand, right_hand: 21점 × (x, y, z), left_hand_world, right_hand_world: 21점 × (x, y, z)
- face: 478점 × (x, y, z)
- blendshapes: 표정 수치 52개 (MediaPipe 순서, 이름은 <out>/blendshape_names.txt)
- left_missing, right_missing, face_missing: 인식 실패 표시. 실패한 부위는 빈 리스트로 둔다.

사용법 (레포 루트에서, motion/requirements.txt를 설치한 가상환경):
    python spark/extract_keypoints.py --manifest C:/signbridge-data/manifests/test5.csv \
        --model C:/signbridge-data/models/holistic_landmarker.task \
        --out C:/signbridge-data/keypoints/test5 --engine spark
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

MAX_SIDE = 1280  # 4K 셀카 영상(PopSign)은 줄여서 넣는다
META_FIELDS = ("gloss", "dataset", "video_id", "signer", "split", "role")
FRAME_FIELDS = (
    "frame",
    "time_ms",
    "pose",
    "pose_world",
    "left_hand",
    "right_hand",
    "left_hand_world",
    "right_hand_world",
    "face",
    "blendshapes",
    "left_missing",
    "right_missing",
    "face_missing",
)
SUMMARY_FIELDS = [
    *META_FIELDS,
    "src_fps",
    "fps",
    "frames",
    "left_missing",
    "right_missing",
    "both_missing",
    "face_missing",
    "seconds",
    "output",
    "error",
]


def flat(landmarks, with_visibility: bool = False) -> list[float]:
    """MediaPipe 점 목록을 [x, y, z, (visibility), ...]로 편다. 인식 실패(None)는 빈 리스트."""
    out: list[float] = []
    for p in landmarks or []:
        out += [p.x, p.y, p.z]
        if with_visibility:
            out.append(p.visibility if p.visibility is not None else 0.0)
    return out


def kept_fps(src_fps: float, target_fps: float) -> float:
    """keep_frame으로 남긴 프레임의 실제 속도."""
    return min(src_fps, target_fps)


def keep_frame(index: int, src_fps: float, target_fps: float) -> bool:
    """원본 index번째 프레임을 남길지 정한다.

    원본이 target_fps보다 빠르면 목표 시각 k/target_fps마다 가장 가까운 원본 프레임 하나만 남긴다
    (index번째 프레임에 가장 가까운 목표 칸 k를 구하고, 그 칸에 가장 가까운 프레임이 index일 때).
    원본이 같거나 느리면 모두 남긴다.
    """
    if src_fps <= target_fps:
        return True

    def nearest(x: float) -> int:
        return int(x + 0.5 + 1e-9)

    k = nearest(index * target_fps / src_fps)
    return nearest(k * src_fps / target_fps) == index


def shrink(frame, max_side: int):
    """긴 변이 max_side보다 크면 비율을 유지해 줄인다. 좌표는 0~1 비율이라 값이 바뀌지 않는다."""
    import cv2

    h, w = frame.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return frame
    return cv2.resize(
        frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
    )


def output_path(out_dir: Path, row: dict) -> Path:
    return out_dir / row["gloss"] / f"{row['dataset']}_{row['video_id']}.parquet"


def frame_values(result) -> dict:
    """HolisticLandmarker 결과 하나를 Parquet 한 줄(프레임) 값으로 바꾼다."""
    return {
        "pose": flat(result.pose_landmarks, with_visibility=True),
        "pose_world": flat(result.pose_world_landmarks),
        "left_hand": flat(result.left_hand_landmarks),
        "right_hand": flat(result.right_hand_landmarks),
        "left_hand_world": flat(result.left_hand_world_landmarks),
        "right_hand_world": flat(result.right_hand_world_landmarks),
        "face": flat(result.face_landmarks),
        "blendshapes": [c.score for c in result.face_blendshapes or []],
        "left_missing": not result.left_hand_landmarks,
        "right_missing": not result.right_hand_landmarks,
        "face_missing": not result.face_landmarks,
    }


def extract_video(row: dict, landmarker, out_dir: Path, target_fps: float):
    """영상 하나를 처리해 Parquet로 저장하고 요약을 돌려준다. landmarker는 이 영상 전용이어야 한다."""
    import cv2
    import mediapipe as mp
    import pyarrow as pa
    import pyarrow.parquet as pq

    started = time.perf_counter()
    cap = cv2.VideoCapture(row["path"])
    if not cap.isOpened():
        raise OSError(f"영상을 열 수 없음: {row['path']}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    fps = kept_fps(src_fps, target_fps)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    cols: dict[str, list] = {k: [] for k in FRAME_FIELDS}
    index = 0
    while cap.grab():  # 건너뛸 프레임은 grab만 하고 이미지로 꺼내지 않는다
        if keep_frame(index, src_fps, target_fps):
            ok, frame = cap.retrieve()
            if not ok:
                break
            ts = int(index / src_fps * 1000)  # 원본 영상 속 실제 시각
            frame = shrink(frame, MAX_SIDE)
            image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
            )
            result = landmarker.detect_for_video(image, ts)
            cols["frame"].append(index)
            cols["time_ms"].append(ts)
            for k, v in frame_values(result).items():
                cols[k].append(v)
            names = out_dir / "blendshape_names.txt"
            if result.face_blendshapes and not names.exists():
                names.parent.mkdir(parents=True, exist_ok=True)
                names.write_text(
                    "\n".join(c.category_name for c in result.face_blendshapes), "utf-8"
                )
        index += 1
    cap.release()

    n = len(cols["frame"])
    if n == 0:
        raise ValueError("읽은 프레임이 없음")
    table = pa.table(cols)
    for key in META_FIELDS:
        table = table.append_column(key, pa.array([row[key]] * n, pa.string()))
    for key, value in (
        ("src_fps", float(src_fps)),
        ("fps", float(fps)),
        ("width", width),
        ("height", height),
    ):
        table = table.append_column(key, pa.array([value] * n))
    target = output_path(out_dir, row)
    target.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, target)

    summary = {k: row[k] for k in META_FIELDS}
    summary.update(
        src_fps=round(src_fps, 2),
        fps=round(fps, 2),
        frames=n,
        left_missing=sum(cols["left_missing"]),
        right_missing=sum(cols["right_missing"]),
        both_missing=sum(
            a and b
            for a, b in zip(cols["left_missing"], cols["right_missing"], strict=True)
        ),
        face_missing=sum(cols["face_missing"]),
        seconds=round(time.perf_counter() - started, 2),
        output=str(target),
        error="",
    )
    return summary


def process_partition(
    rows: Iterable, model: str, out_dir: str, target_fps: float
) -> Iterator[dict]:
    """영상 여러 개를 차례로 처리한다.

    모델 파일은 파티션마다 한 번만 읽고, MediaPipe 인스턴스는 영상마다 새로 만든다.
    VIDEO 모드는 앞 프레임의 손 위치를 이어서 추적하므로, 인스턴스를 영상끼리 같이 쓰면
    앞 영상의 추적 상태가 다음 영상 첫 프레임에 섞여 처리 순서(single/Spark)마다 결과가 달라진다.
    """
    os.environ.setdefault("GLOG_minloglevel", "2")
    from mediapipe.tasks.python import BaseOptions, vision

    options = vision.HolisticLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=Path(model).read_bytes()),
        running_mode=vision.RunningMode.VIDEO,
        output_face_blendshapes=True,
    )
    for row in rows:
        row = row.asDict() if hasattr(row, "asDict") else dict(row)
        try:
            with vision.HolisticLandmarker.create_from_options(options) as landmarker:
                summary = extract_video(row, landmarker, Path(out_dir), target_fps)
        except (OSError, ValueError, RuntimeError) as e:  # 영상 하나가 실패해도 계속
            summary = {k: row.get(k, "") for k in META_FIELDS}
            summary["error"] = f"{type(e).__name__}: {e}"
        yield summary


def default_master(cpu_count: int | None = None) -> str:
    """Spark 로컬 기본 마스터: 코어 절반만 동시에 쓰고, 실패한 작업은 한 번 더 시도한다.

    Windows에서는 작업마다 Python 워커를 새로 띄우고, 워커가 Spark에 다시 접속하기를 정해진
    시간(Spark 안에 고정)만 기다린다. 코어를 다 쓰면(local[*]) 먼저 뜬 워커의 MediaPipe가 CPU를
    차지해 늦게 뜬 워커가 시간 안에 접속하지 못하고 작업 전체가 실패한다(#72).
    local[N,2]의 2는 작업 하나가 실패했을 때 한 번 더 시도한다는 뜻이다. 영상마다 Parquet를
    덮어쓰므로 다시 시도해도 결과가 같다.
    """
    n = max(1, (cpu_count or os.cpu_count() or 2) // 2)
    return f"local[{n},2]"


def run_spark(
    rows: list[dict],
    manifest: Path,
    model: str,
    out: str,
    target_fps: float,
    master: str,
    partitions: int,
):
    from pyspark.sql import SparkSession

    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    spark = (
        SparkSession.builder.master(master).appName("extract_keypoints").getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    try:
        df = spark.read.option("header", True).csv(str(manifest))
        n_part = partitions or spark.sparkContext.defaultParallelism
        return (
            df.repartition(n_part)
            .rdd.mapPartitions(lambda it: process_partition(it, model, out, target_fps))
            .collect()
        )
    finally:
        spark.stop()


def write_summary(path: Path, summaries: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(summaries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--engine", choices=["spark", "single"], default="spark")
    parser.add_argument(
        "--master",
        default=default_master(),
        help="Spark 마스터 (기본: 코어 절반, 실패 시 한 번 더 시도. 예: local[8,2])",
    )
    parser.add_argument("--partitions", type=int, default=0, help="0이면 코어 수")
    parser.add_argument("--target-fps", type=float, default=30.0)
    args = parser.parse_args(argv)

    with args.manifest.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    args.out.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if args.engine == "single":
        summaries = list(
            process_partition(rows, str(args.model), str(args.out), args.target_fps)
        )
    else:
        summaries = run_spark(
            rows,
            args.manifest,
            str(args.model),
            str(args.out),
            args.target_fps,
            args.master,
            args.partitions,
        )
    elapsed = time.perf_counter() - started
    write_summary(args.out / f"_summary_{args.engine}.csv", summaries)

    done = [s for s in summaries if not s.get("error")]
    frames = sum(int(s["frames"]) for s in done)
    print(
        f"[{args.engine}] 영상 {len(done)}/{len(summaries)}개, 프레임 {frames}개, {elapsed:.1f}초"
    )
    if frames:
        both = sum(int(s["both_missing"]) for s in done)
        face = sum(int(s["face_missing"]) for s in done)
        print(
            f"  영상당 {elapsed / len(done):.2f}초, 두 손 모두 인식 실패 {100 * both / frames:.1f}%, "
            f"얼굴 인식 실패 {100 * face / frames:.1f}%"
        )
    failed = [s for s in summaries if s.get("error")]
    if failed:
        print(
            f"  실패 {len(failed)}개 (예: {failed[0]['video_id']} {failed[0]['error']})"
        )
    print(f"  저장: {args.out}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
