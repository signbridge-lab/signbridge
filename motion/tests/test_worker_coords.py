"""어깨 기준 좌표(shoulder-v1) 변환을 가짜 키포인트로 시험한다.

식은 shared/schemas/proposals/0004-keypoint-coords.md 3장. 실제 키포인트는 레포에 넣지 않는다.
"""

import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from motion.worker import build_pack, keystore
from motion.worker.app import create_app
from motion.worker.clips import FIELDS, PackClipStore, to_frames
from motion.worker.service import MotionWorker
from motion.worker.transform import RAW, SHOULDER, CannotConvert, to_shoulder

WIDTH, HEIGHT = 640, 480
LENGTH = 0.34  # 3D 어깨 너비(m)
SPAN = 210.0  # 화면 어깨 너비(픽셀)
MIDDLE = np.array([330.0, 300.0])  # 화면 어깨 가운데(픽셀)
SIZE = np.array([WIDTH, HEIGHT], dtype=float)
TRACE = "6f1c2a90-3b5e-4d7a-9c41-2e8b7f0d5a13"


def words(*glosses):
    return {
        "msg_id": "3f0e8c1a-5b7d-4e8a-9c21-7d4e5f6a8b90",
        "source": "llm",
        "created_at": "2026-12-10T09:00:02Z",
        "trace_id": TRACE,
        "payload": {
            "signs": [{"gloss": g, "type": "word"} for g in glosses],
            "sentence_type": "statement",
            "start_ms": 0,
            "end_ms": 0,
        },
    }


def person(frames=5, seed=0):
    """어깨 자리만 정해 두고 나머지 점은 아무 값이나 넣은 클립.

    3D 어깨 가운데는 프레임마다 다르고(짐작한 골반이 흔들리는 것처럼), 3D 손은 일부러 몸의 손목에서
    조금 떨어뜨려 둔다.
    """
    rng = np.random.default_rng(seed)
    world = rng.normal(0, 0.2, (frames, 33, 3))
    drift = rng.normal(0, 0.05, (frames, 1, 3))
    half = np.array([LENGTH / 2, 0, 0])
    world[:, 11] = drift[:, 0] + half
    world[:, 12] = drift[:, 0] - half

    pose = np.concatenate(
        [
            rng.uniform(0.2, 0.8, (frames, 33, 2)),
            rng.normal(0, 0.3, (frames, 33, 1)),
            rng.uniform(0, 1, (frames, 33, 1)),
        ],
        axis=-1,
    )
    pose[:, 11, :2] = (MIDDLE + [SPAN / 2, 0]) / SIZE
    pose[:, 12, :2] = (MIDDLE - [SPAN / 2, 0]) / SIZE
    pose[:, 0, :2] = (MIDDLE - [0, SPAN / 2]) / SIZE  # 코: 어깨 가운데에서 위로 반 너비

    arrays = {
        "pose": pose.reshape(frames, -1),
        "pose_world": world.reshape(frames, -1),
        "blendshapes": rng.uniform(0, 1, (frames, 52)),
    }
    for side, wrist in (("left", 15), ("right", 16)):
        shape = rng.normal(0, 0.03, (frames, 21, 3))
        shape[:, 0] = 0
        arrays[f"{side}_hand_world"] = (world[:, [wrist]] + 0.05 + shape).reshape(
            frames, -1
        )
        hand = np.concatenate(
            [
                rng.uniform(0.2, 0.8, (frames, 21, 2)),
                rng.normal(0, 0.05, (frames, 21, 1)),
            ],
            axis=-1,
        )
        arrays[f"{side}_hand"] = hand.reshape(frames, -1)
    return arrays


def points(arrays, name):
    return arrays[name].reshape(len(arrays[name]), -1, 4 if name == "pose" else 3)


# --- 계산 ---


def test_3d_shoulders_sit_at_half_a_width_in_every_frame():
    world = points(to_shoulder(person(), WIDTH, HEIGHT), "pose_world")

    assert world[:, 11] == pytest.approx(np.tile([0.5, 0, 0], (5, 1)), abs=1e-9)
    assert world[:, 12] == pytest.approx(np.tile([-0.5, 0, 0], (5, 1)), abs=1e-9)


def test_3d_points_keep_their_place_from_the_shoulders():
    before = person()
    world = points(before, "pose_world")
    center = (world[:, [11]] + world[:, [12]]) / 2

    after = points(to_shoulder(before, WIDTH, HEIGHT), "pose_world")

    assert after == pytest.approx((world - center) / LENGTH)


def test_3d_hands_are_put_back_on_the_body_wrist_with_the_same_shape():
    before = person()
    after = to_shoulder(before, WIDTH, HEIGHT)
    body = points(after, "pose_world")

    for side, wrist in (("left", 15), ("right", 16)):
        old = points(before, f"{side}_hand_world")
        new = points(after, f"{side}_hand_world")
        assert new[:, 0] == pytest.approx(
            body[:, wrist]
        )  # 손목이 몸의 손목과 같은 자리
        assert new - new[:, [0]] == pytest.approx((old - old[:, [0]]) / LENGTH)


def test_screen_x_and_y_share_one_unit():
    after = points(to_shoulder(person(), WIDTH, HEIGHT), "pose")

    # 가로 640, 세로 480인 화면에서 옆으로 105픽셀과 위로 105픽셀이 같은 0.5가 된다
    assert after[:, 11, :2] == pytest.approx(np.tile([0.5, 0], (5, 1)), abs=1e-9)
    assert after[:, 12, :2] == pytest.approx(np.tile([-0.5, 0], (5, 1)), abs=1e-9)
    assert after[:, 0, :2] == pytest.approx(np.tile([0, -0.5], (5, 1)), abs=1e-9)


def test_screen_points_use_pixels_and_z_only_changes_unit():
    before = person()
    after = to_shoulder(before, WIDTH, HEIGHT)

    for name in ("pose", "left_hand", "right_hand"):
        old, new = points(before, name), points(after, name)
        assert new[..., :2] == pytest.approx((old[..., :2] * SIZE - MIDDLE) / SPAN)
        assert new[..., 2] == pytest.approx(old[..., 2] * WIDTH / SPAN)
    assert points(after, "pose")[..., 3] == pytest.approx(
        points(before, "pose")[..., 3]
    )
    assert after["blendshapes"] == pytest.approx(before["blendshapes"])


def test_screen_zero_is_one_per_clip_so_body_movement_stays():
    before = person()
    moved = points(before, "pose").copy()
    moved[2, :, 0] += 21 / WIDTH  # 한 프레임에서만 몸이 옆으로 21픽셀 움직인다
    before["pose"] = moved.reshape(5, -1)

    after = points(to_shoulder(before, WIDTH, HEIGHT), "pose")

    middle = (after[:, 11, :2] + after[:, 12, :2]) / 2
    assert middle[2] == pytest.approx([0.1, 0])
    assert middle[[0, 1, 3, 4]] == pytest.approx(np.zeros((4, 2)), abs=1e-9)


def test_input_arrays_are_not_changed():
    before = person()
    copy = {name: values.copy() for name, values in before.items()}

    to_shoulder(before, WIDTH, HEIGHT)

    for name in FIELDS:
        assert np.array_equal(before[name], copy[name])


# --- 못 잡은 프레임 ---


def test_missing_hand_stays_missing():
    before = person()
    for name in ("left_hand", "left_hand_world"):
        before[name][[1, 2]] = np.nan

    frames = to_frames(to_shoulder(before, WIDTH, HEIGHT))

    gone = [False, True, True, False, False]
    assert [f["left_hand"] is None for f in frames] == gone
    assert [f["left_hand_world"] is None for f in frames] == gone
    assert all(f["right_hand"] is not None for f in frames)


def test_frame_without_body_loses_3d_hands_but_keeps_screen_hands():
    before = person()
    for name in ("pose", "pose_world"):
        before[name][3] = np.nan

    frames = to_frames(to_shoulder(before, WIDTH, HEIGHT))

    assert frames[3]["pose"] is None and frames[3]["pose_world"] is None
    assert frames[3]["right_hand_world"] is None  # 손목 자리를 알 수 없다
    assert frames[3]["right_hand"] is not None  # 화면 값은 클립의 기준 하나로 바꾼다
    assert frames[2]["right_hand_world"] is not None


def test_clip_without_any_shoulder_cannot_be_converted():
    before = person()
    before["pose_world"][:] = np.nan
    with pytest.raises(CannotConvert, match="3D 어깨 너비를 잰 프레임이 없음"):
        to_shoulder(before, WIDTH, HEIGHT)

    before = person()
    before["pose"][:] = np.nan
    with pytest.raises(CannotConvert, match="화면 어깨 너비를 잰 프레임이 없음"):
        to_shoulder(before, WIDTH, HEIGHT)


# --- 클립 폴더 만들기 ---


def table_of(arrays, width=WIDTH, height=HEIGHT):
    """spark/extract_keypoints.py 결과와 같은 열을 가진 표."""
    rows = []
    for n in range(len(arrays["pose"])):
        row = {"frame": n, "fps": 30.0, "time_ms": round(n * 1000 / 30)}
        row.update({name: arrays[name][n].tolist() for name in FIELDS})
        rows.append(row)
    table = pd.DataFrame(rows)
    return table if width is None else table.assign(width=width, height=height)


def build(tmp_path, tables, *more):
    """tables = {글로스: 표}로 build_pack.main을 돌리고 (종료 코드, 클립 폴더)를 돌려준다."""
    keypoints, out = tmp_path / "kp", tmp_path / "pack"
    lines = ["gloss,dataset,video_id,role"]
    for gloss, table in tables.items():
        (keypoints / gloss).mkdir(parents=True, exist_ok=True)
        table.to_parquet(keypoints / gloss / "asl_citizen_v1.parquet")
        lines.append(f"{gloss},asl_citizen,v1,motion_db")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    args = ["--manifest", manifest, "--keypoints", keypoints, "--out", out, "--no-fill"]
    return build_pack.main([str(a) for a in [*args, *more]]), out


def index_of(out):
    return json.loads((out / "index.json").read_text(encoding="utf-8"))


def test_cut_clip_records_the_image_size():
    table = table_of(person(4), width=None)

    _, info = build_pack.cut_clip(table.assign(width=1280, height=720), None, None)
    assert (info["width"], info["height"]) == (1280, 720)
    _, info = build_pack.cut_clip(table, None, None)  # 크기 열이 없는 표
    assert "width" not in info and "height" not in info


def test_build_pack_stores_shoulder_values_by_default(tmp_path):
    arrays = person(30, seed=1)
    code, out = build(tmp_path, {"OLD": table_of(arrays)})

    assert code == 0
    index = index_of(out)
    assert index["coords"] == "shoulder-v1"
    assert (index["clips"]["OLD"]["width"], index["clips"]["OLD"]["height"]) == (
        640,
        480,
    )
    pack = PackClipStore(out)
    assert pack.coords == SHOULDER
    wanted = to_frames(to_shoulder(arrays, WIDTH, HEIGHT))
    assert pack.get("OLD").frames == wanted
    assert wanted[0]["pose_world"][33:36] == pytest.approx([0.5, 0, 0], abs=1e-5)


def test_build_pack_keeps_raw_values_when_asked(tmp_path):
    arrays = person(30, seed=1)
    code, out = build(tmp_path, {"OLD": table_of(arrays)}, "--coords", "mediapipe-raw")

    assert code == 0
    assert index_of(out)["coords"] == "mediapipe-raw"
    pack = PackClipStore(out)
    assert pack.coords == RAW
    assert pack.get("OLD").frames == to_frames(arrays)


def test_build_pack_uses_each_videos_own_size(tmp_path):
    wide = person(30, seed=3)
    code, out = build(
        tmp_path,
        {"OLD": table_of(person(30)), "SKY": table_of(wide, 1920, 1080)},
        "--coords",
        "shoulder-v1",
    )

    assert code == 0
    assert PackClipStore(out).get("SKY").frames == to_frames(
        to_shoulder(wide, 1920, 1080)
    )


def test_build_pack_skips_clips_it_cannot_convert(tmp_path, capsys):
    blind = person(30, seed=2)
    blind["pose"][:] = np.nan
    tables = {
        "OLD": table_of(person(30)),
        "MAN": table_of(person(30), width=None),
        "BOY": table_of(blind),
    }
    code, out = build(tmp_path, tables, "--coords", "shoulder-v1")

    assert code == 1
    assert PackClipStore(out).glosses() == {"OLD"}
    errors = capsys.readouterr().err
    assert "MAN: 영상 크기가 없어 어깨 기준으로 못 바꿈" in errors
    assert "BOY: 화면 어깨 너비를 잰 프레임이 없음" in errors
    # 같은 표로 MediaPipe 값 그대로는 만들 수 있다
    assert build(tmp_path, tables, "--coords", "mediapipe-raw")[0] == 0


# --- 워커 ---


@pytest.fixture
def shoulder_pack(tmp_path):
    clips = {
        gloss: to_shoulder(person(frames, seed), WIDTH, HEIGHT)
        for seed, (gloss, frames) in enumerate({"OLD": 30, "MAN": 33}.items())
    }
    build_pack.write_pack(tmp_path, clips, coords=SHOULDER)
    return PackClipStore(tmp_path)


def test_worker_labels_the_document_with_the_packs_coords(shoulder_pack):
    store = keystore.MemoryKeyStore()
    worker = MotionWorker(shoulder_pack, store)
    outcome = worker.handle(words("OLD", "MAN"))

    assert outcome.ok and worker.coords == SHOULDER
    document = json.loads(store.values[f"motion:{TRACE}"])
    assert (document["version"], document["coords"]) == (1, "shoulder-v1")
    assert document["frame_count"] == len(document["frames"]) == 30 + 6 + 33
    first = document["frames"][0]
    assert {name: len(first[name]) for name in FIELDS} == FIELDS
    assert first == shoulder_pack.get("OLD").frames[0]  # 워커는 값을 바꾸지 않는다
    assert first["pose"][44:46] == pytest.approx([0.5, 0], abs=1e-5)  # 11번 점
    assert document["frames"][30] is None  # 단어 사이 빈 구간은 그대로


def test_pack_without_coords_is_read_as_raw(tmp_path):
    build_pack.write_pack(tmp_path, {"OLD": person(30)})
    index = index_of(tmp_path)
    del index["coords"]  # 이 기능 전에 만든 클립 폴더
    (tmp_path / "index.json").write_text(json.dumps(index), encoding="utf-8")

    store = keystore.MemoryKeyStore()
    pack = PackClipStore(tmp_path)
    assert pack.coords == RAW
    assert MotionWorker(pack, store).handle(words("OLD")).ok
    document = json.loads(store.values[f"motion:{TRACE}"])
    assert (document["version"], document["coords"]) == (0, "mediapipe-raw")


def test_pack_with_unknown_coords_is_refused(tmp_path):
    build_pack.write_pack(tmp_path, {"OLD": person(30)}, coords="hip-v9")

    with pytest.raises(ValueError, match="모르는 좌표 이름: 'hip-v9'"):
        PackClipStore(tmp_path)


def test_health_tells_which_coords_are_served(shoulder_pack):
    worker = MotionWorker(shoulder_pack, keystore.MemoryKeyStore())
    with TestClient(create_app(worker)) as client:
        assert client.get("/health").json() == {
            "status": "ok",
            "clips": 2,
            "coords": "shoulder-v1",
        }
