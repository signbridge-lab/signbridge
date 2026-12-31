"""WiLoR 손을 MediaPipe 표에 합치는 규칙을 영상과 모델 없이, 작은 표로 시험한다."""

import merge_wilor_hands as mw
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import run_wilor as rw

WIDTH, HEIGHT = 640, 480
FOCAL = 1000.0


def mediapipe_table(n=3):
    """프레임 n개짜리 MediaPipe 결과. 왼손은 한 번도 못 잡았고(list<null>), 오른손은 모두 잡았다."""
    rng = np.random.default_rng(0)
    return pa.table({
        "frame": list(range(n)),
        "time_ms": [i * 1000 / 30 for i in range(n)],
        "pose_world": [rng.normal(size=33 * 3).tolist() for _ in range(n)],
        "left_hand": pa.array([[] for _ in range(n)], pa.list_(pa.null())),
        "right_hand": [rng.random(63).tolist() for _ in range(n)],
        "left_hand_world": pa.array([[] for _ in range(n)], pa.list_(pa.null())),
        "right_hand_world": [rng.normal(size=63).tolist() for _ in range(n)],
        "face": [rng.random(6).tolist() for _ in range(n)],
        "left_missing": [True] * n,
        "right_missing": [False] * n,
        "width": [WIDTH] * n,
        "height": [HEIGHT] * n,
    })


def wilor_result(n=3, left=(True, True, False), right=(False, True, True)):
    """run_wilor.py가 저장하는 npz와 같은 모양. left/right는 프레임마다 그 손을 잡았는지."""
    rng = np.random.default_rng(1)
    kp3d = rng.normal(scale=0.05, size=(n, 2, 21, 3))
    cam_t = np.tile(np.array([0.0, 0.0, 2.0]), (n, 2, 1))
    kp2d = np.zeros((n, 2, 21, 2))
    for i in range(n):
        for s in range(2):
            kp2d[i, s] = rw.project(kp3d[i, s], cam_t[i, s], FOCAL, WIDTH, HEIGHT)
    conf = np.array([[0.9 if lf else 0.0, 0.8 if rt else 0.0] for lf, rt in zip(left, right, strict=True)])
    return {
        "frame": np.arange(n), "width": WIDTH, "height": HEIGHT, "conf": conf,
        "kp2d": kp2d, "kp3d": kp3d, "cam_t": cam_t, "focal": np.full(n, FOCAL),
    }


def test_missing_flags_follow_wilor_only():
    table, _ = mw.merge_hands(mediapipe_table(), wilor_result())
    assert table["left_missing"].to_pylist() == [False, False, True]
    assert table["right_missing"].to_pylist() == [True, False, False]
    # MediaPipe가 잡았던 오른손이라도 WiLoR이 못 잡은 프레임은 비운다
    assert table["right_hand"].to_pylist()[0] == []
    assert table["right_hand_world"].to_pylist()[0] == []


def test_hand_values_follow_holistic_rules():
    before, w = mediapipe_table(), wilor_result()
    table, _ = mw.merge_hands(before, w)
    hand = np.array(table["left_hand"].to_pylist()[0]).reshape(21, 3)
    world = np.array(table["left_hand_world"].to_pylist()[0]).reshape(21, 3)
    pose_world = np.array(before["pose_world"].to_pylist()[0]).reshape(33, 3)
    # 화면 좌표는 0~1 비율, 손목 깊이는 0
    assert np.allclose(hand[:, 0], w["kp2d"][0, 0, :, 0] / WIDTH)
    assert np.allclose(hand[:, 1], w["kp2d"][0, 0, :, 1] / HEIGHT)
    assert hand[0, 2] == 0
    # world 손목은 MediaPipe 몸의 왼손목(15번)과 같은 자리, 손 모양은 WiLoR 것
    assert np.allclose(world[0], pose_world[15])
    assert np.allclose(world - world[0], w["kp3d"][0, 0] - w["kp3d"][0, 0, 0])
    right_world = np.array(table["right_hand_world"].to_pylist()[1]).reshape(21, 3)
    assert np.allclose(right_world[0], np.array(before["pose_world"].to_pylist()[1]).reshape(33, 3)[16])


def test_other_columns_stay_and_null_list_becomes_double():
    before = mediapipe_table()
    table, _ = mw.merge_hands(before, wilor_result())
    assert table.column_names == before.column_names
    for name in ("frame", "time_ms", "pose_world", "face", "width", "height"):
        assert table[name].equals(before[name])
    assert table.schema.field("left_hand").type == pa.list_(pa.float64())
    assert table.schema.metadata[b"hand_source"] == b"wilor"


def test_null_list_stays_when_wilor_also_found_nothing():
    table, _ = mw.merge_hands(mediapipe_table(), wilor_result(left=(False, False, False)))
    assert table.schema.field("left_hand").type == pa.list_(pa.null())
    assert table["left_missing"].to_pylist() == [True, True, True]


def test_different_frames_or_size_are_refused():
    w = wilor_result()
    w["frame"] = np.array([0, 2, 4])
    with pytest.raises(ValueError):
        mw.merge_hands(mediapipe_table(), w)
    w = wilor_result()
    w["width"] = 1280
    with pytest.raises(ValueError):
        mw.merge_hands(mediapipe_table(), w)


def merge_folders(tmp_path):
    """합치기에 넣을 폴더 한 벌: 목록 CSV, MediaPipe Parquet 하나, WiLoR npz 하나."""
    manifest = tmp_path / "list.csv"
    manifest.write_text("gloss,dataset,video_id\nBUY,asl_citizen,1\n", encoding="utf-8")
    source = tmp_path / "mediapipe" / "BUY" / "asl_citizen_1.parquet"
    source.parent.mkdir(parents=True)
    pq.write_table(mediapipe_table(), source)
    wilor = tmp_path / "wilor_raw"
    wilor.mkdir()
    np.savez(wilor / "BUY__asl_citizen_1.npz", **wilor_result())
    return ["--manifest", str(manifest), "--mediapipe", str(source.parents[1]), "--wilor", str(wilor)], source


def test_main_writes_to_a_new_folder_and_keeps_source(tmp_path):
    args, source = merge_folders(tmp_path)
    before = source.read_bytes()
    assert mw.main([*args, "--out", str(tmp_path / "wilor_hands")]) == 0
    assert source.read_bytes() == before
    merged = pq.read_table(tmp_path / "wilor_hands" / "BUY" / "asl_citizen_1.parquet")
    assert merged["left_missing"].to_pylist() == [False, False, True]


@pytest.mark.parametrize("same", ["mediapipe", "wilor_raw/../mediapipe"])
def test_main_stops_when_out_is_the_mediapipe_folder(tmp_path, capsys, same):
    args, source = merge_folders(tmp_path)
    before = source.read_bytes()
    assert mw.main([*args, "--out", str(tmp_path / same)]) != 0
    assert "--mediapipe" in capsys.readouterr().err
    assert source.read_bytes() == before
    assert sorted(p.name for p in source.parents[1].iterdir()) == ["BUY"]  # 요약 파일도 쓰지 않는다


def test_pick_part_splits_by_word():
    rows = [{"gloss": g, "video_id": str(i)} for i, g in enumerate(["B", "A", "C", "A", "D"])]
    assert rw.pick_part(rows, "") == rows
    assert [r["gloss"] for r in rw.pick_part(rows, "0/2")] == ["A", "C", "A"]
    assert [r["gloss"] for r in rw.pick_part(rows, "1/2")] == ["B", "D"]
