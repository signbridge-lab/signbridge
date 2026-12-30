"""MediaPipe Parquet(몸, 얼굴, 표정)에 WiLoR 손을 넣어 같은 형식의 Parquet로 저장한다.

실행 (motion/requirements.txt 환경):
    python motion/extract_wilor/merge_wilor_hands.py --manifest <목록.csv> `
        --mediapipe <spark/extract_keypoints.py 결과 폴더> --wilor <run_wilor.py 결과 폴더> --out <새 폴더>

바꾸는 열: left_hand, right_hand, left_hand_world, right_hand_world, left_missing, right_missing
그대로 두는 열: pose, pose_world, face, blendshapes, face_missing 과 나머지 전부 (MediaPipe 값)

값 맞추는 방법 (MediaPipe Holistic의 규칙을 그대로 따른다)
- left_hand, right_hand: 21점 x (x, y, z). x, y는 화면 비율(0~1). z는 손목을 0으로 한 깊이이고
  x와 같은 비율 단위다(카메라에 가까울수록 작다). WiLoR 3D 관절을 손목 깊이에서 화면에 비춘 크기로 바꿔 넣는다.
- left_hand_world, right_hand_world: 21점 x (x, y, z) 미터. Holistic은 손목이 pose_world의 손목(15, 16번)과
  정확히 같은 자리다. 그래서 "MediaPipe pose_world 손목 + (WiLoR 관절 - WiLoR 손목)"으로 넣는다.
  손 크기는 WiLoR(MANO) 것을 그대로 쓴다(크기 보정 안 함).
- WiLoR이 손을 못 잡은 프레임은 빈 리스트와 missing=True (MediaPipe 손으로 채우지 않는다).

어떤 방법으로 뽑았는지는 Parquet 파일의 메타데이터(hand_source=wilor)와 폴더의 _source.json에 적는다.
MediaPipe 원본 폴더는 바꾸지 않는다. `--out`이 `--mediapipe`와 같은 폴더면 원본이 덮어써지므로 시작할 때 멈춘다.
결과 Parquet은 레포에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

HAND_COLS = ("left_hand", "right_hand", "left_hand_world", "right_hand_world", "left_missing", "right_missing")
# (npz 안의 손 순서, 열 이름 앞부분, pose_world의 손목 번호)
SIDES = ((0, "left", 15), (1, "right", 16))


def merge_hands(table: pa.Table, w) -> tuple[pa.Table, dict]:
    """MediaPipe 표 하나의 손 열을 WiLoR 값(w: run_wilor.py가 저장한 npz)으로 바꾼다.

    프레임 번호나 영상 크기가 서로 다르면 ValueError. 돌려주는 값은 (새 표, 손 열에 넣은 값).
    """
    t = table.to_pydict()
    W, H = float(w["width"]), float(w["height"])
    if list(t["frame"]) != [int(x) for x in w["frame"]] or (W, H) != (float(t["width"][0]), float(t["height"][0])):
        raise ValueError(
            f"프레임 번호나 영상 크기가 다름 (MediaPipe {len(t['frame'])}프레임, WiLoR {len(w['frame'])}프레임)"
        )
    new = {c: [] for c in HAND_COLS}
    for i in range(len(t["frame"])):
        pose_world = np.asarray(t["pose_world"][i], float).reshape(-1, 3) if t["pose_world"][i] else None
        for side, key, wrist_idx in SIDES:
            if w["conf"][i][side] <= 0:
                new[f"{key}_hand"].append([])
                new[f"{key}_hand_world"].append([])
                new[f"{key}_missing"].append(True)
                continue
            uv = w["kp2d"][i][side].astype(float)
            j = w["kp3d"][i][side].astype(float)
            cam = j + w["cam_t"][i][side].astype(float)
            z = (cam[:, 2] - cam[0, 2]) * float(w["focal"][i]) / cam[0, 2] / W
            hand = np.column_stack([uv[:, 0] / W, uv[:, 1] / H, z])
            world = (j - j[0]) + (pose_world[wrist_idx] if pose_world is not None else 0.0)
            new[f"{key}_hand"].append(hand.reshape(-1).tolist())
            new[f"{key}_hand_world"].append(world.reshape(-1).tolist())
            new[f"{key}_missing"].append(False)
    for c in HAND_COLS:
        idx = table.schema.get_field_index(c)
        typ = table.schema.field(c).type
        # MediaPipe가 한 번도 못 잡은 손은 열 형식이 list<null>이다. WiLoR 값이 있으면 list<double>로 바꾼다.
        if pa.types.is_list(typ) and pa.types.is_null(typ.value_type) and any(new[c]):
            typ = pa.list_(pa.float64())
        table = table.set_column(idx, pa.field(c, typ), pa.array(new[c], typ))
    meta = dict(table.schema.metadata or {})
    meta.update({
        b"hand_source": b"wilor",
        b"body_face_source": b"mediapipe_holistic",
        b"hand_world_rule": b"mediapipe pose_world wrist + (wilor joint - wilor wrist), meters, no size correction",
        b"hand_z_rule": b"wrist=0, same unit as x (image width ratio)",
    })
    return table.replace_schema_metadata(meta), new


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--mediapipe", type=Path, required=True)
    ap.add_argument("--wilor", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    # 결과 파일 이름이 원본과 같아서, 같은 폴더에 쓰면 MediaPipe 원본 Parquet이 덮어써진다
    if args.out.resolve() == args.mediapipe.resolve():
        print(f"--out이 --mediapipe와 같은 폴더입니다({args.out}). MediaPipe 원본이 덮어써지므로 다른 폴더를 주세요.",
              file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)

    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8-sig")))
    summary = []
    problems = []
    for row in rows:
        name = f"{row['dataset']}_{row['video_id']}"
        src = args.mediapipe / row["gloss"] / f"{name}.parquet"
        raw = args.wilor / f"{row['gloss']}__{name}.npz"
        who = {"gloss": row["gloss"], "dataset": row["dataset"], "video_id": row["video_id"]}
        # 영상 하나가 안 맞아도 멈추지 않고 적어 두고 넘어간다
        if not src.exists() or not raw.exists():
            problems.append({**who, "problem": "MediaPipe 파일 없음" if not src.exists() else "WiLoR 파일 없음"})
            continue
        before = pq.read_table(src)
        try:
            table, new = merge_hands(before, np.load(raw))
        except ValueError as e:
            problems.append({**who, "problem": str(e)})
            continue
        dst = args.out / row["gloss"] / f"{name}.parquet"
        dst.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, dst)
        old_left, old_right = before["left_missing"].to_pylist(), before["right_missing"].to_pylist()
        summary.append({
            **who, "frames": table.num_rows,
            "left_missing": sum(new["left_missing"]), "right_missing": sum(new["right_missing"]),
            "both_missing": sum(a and b for a, b in zip(new["left_missing"], new["right_missing"], strict=True)),
            "mediapipe_left_missing": sum(old_left), "mediapipe_right_missing": sum(old_right),
            "output": str(dst),
        })
    fields = ["gloss", "dataset", "video_id", "frames", "left_missing", "right_missing", "both_missing",
              "mediapipe_left_missing", "mediapipe_right_missing", "output"]
    with (args.out / "_summary_wilor_hands.csv").open("w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields)
        wr.writeheader()
        wr.writerows(summary)
    (args.out / "_source.json").write_text(json.dumps({
        "hands": "WiLoR (github.com/rolpotamias/WiLoR, CC BY-NC-ND) + MANO (non-commercial research license)",
        "body_face_blendshapes": "MediaPipe Holistic, same as spark/extract_keypoints.py",
        "changed_columns": list(HAND_COLS),
        "hand_world": "MediaPipe pose_world wrist + (WiLoR joint - WiLoR wrist), meters, hand size from MANO, not rescaled",
        "hand_z": "wrist = 0, same unit as x (ratio of image width), smaller = closer to camera",
        "missing_hands": "frames where WiLoR found no hand stay empty (not filled from MediaPipe)",
    }, ensure_ascii=False, indent=2), "utf-8")
    with (args.out / "_problems.csv").open("w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["gloss", "dataset", "video_id", "problem"])
        wr.writeheader()
        wr.writerows(problems)
    print(f"{len(summary)}개 저장: {args.out}, 못 만든 영상 {len(problems)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
