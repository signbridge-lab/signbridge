"""모션 워커를 가짜 키포인트로 시험한다. 실제 키포인트(ASL Citizen)는 레포에 넣지 않는다."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from motion.worker import build_pack, keystore
from motion.worker.app import create_app
from motion.worker.clips import FIELDS, ClipNotFound, PackClipStore
from motion.worker.concat import concatenate, gap_frames
from motion.worker.service import MotionWorker

EXAMPLES = (
    Path(__file__).resolve().parents[2] / "shared" / "schemas" / "examples" / "valid"
)
TRACE = "6f1c2a90-3b5e-4d7a-9c41-2e8b7f0d5a13"
LENGTHS = {"SHINE": 47, "SMALL": 49, "STAR": 44, "OLD": 30, "MAN": 33}
# 이 파일의 가짜 표는 사람 모양이 아니라서(모든 점이 같은 값) 어깨 기준으로 바꿀 수 없다.
# 어깨 기준 계산은 test_worker_coords.py에서 시험한다.
RAW_PACK = ["--coords", "mediapipe-raw"]


def fake_arrays(frames, value=0.5, no_left=()):
    """모든 값이 value인 클립. no_left에 든 프레임은 왼손을 못 잡은 것으로 만든다."""
    arrays = {name: np.full((frames, width), value) for name, width in FIELDS.items()}
    for name in ("left_hand", "left_hand_world"):
        arrays[name][list(no_left)] = np.nan
    return arrays


def gloss_message(*signs, trace_id=TRACE, sentence_type="statement"):
    return {
        "msg_id": "3f0e8c1a-5b7d-4e8a-9c21-7d4e5f6a8b90",
        "source": "llm",
        "created_at": "2026-12-10T09:00:02Z",
        "trace_id": trace_id,
        "payload": {
            "signs": [{"gloss": g, "type": t} for g, t in signs],
            "sentence_type": sentence_type,
            "start_ms": 0,
            "end_ms": 0,
        },
    }


def words(*glosses):
    return gloss_message(*((g, "word") for g in glosses))


@pytest.fixture
def pack(tmp_path):
    clips = {
        g: fake_arrays(n, value=i / 10) for i, (g, n) in enumerate(LENGTHS.items())
    }
    build_pack.write_pack(tmp_path, clips)
    return PackClipStore(tmp_path)


@pytest.fixture
def store():
    return keystore.MemoryKeyStore()


@pytest.fixture
def worker(pack, store):
    return MotionWorker(pack, store)


class FlakyStore(keystore.MemoryKeyStore):
    """처음 failures번은 저장에 실패한다."""

    def __init__(self, failures):
        super().__init__()
        self.failures, self.calls = failures, 0

    def put(self, trace_id, document):
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionError("redis down")
        return super().put(trace_id, document)


# --- 클립 폴더 만들기·읽기 ---


def test_pack_roundtrip_marks_missing_hand_as_none(tmp_path):
    arrays = fake_arrays(4, value=0.123456789, no_left=[1, 2])
    build_pack.write_pack(tmp_path, {"HAPPY": arrays}, {"HAPPY": {"video_id": "v1"}})
    pack = PackClipStore(tmp_path)

    assert pack.glosses() == {"HAPPY"}
    assert pack.fps == 30
    clip = pack.get("HAPPY")
    assert len(clip.frames) == 4
    assert set(clip.frames[0]) == set(FIELDS)
    assert [f["left_hand"] is None for f in clip.frames] == [False, True, True, False]
    assert clip.frames[1]["left_hand_world"] is None
    assert clip.frames[1]["right_hand"] == [0.12346] * 63  # 소수 5자리로 줄인다
    index = json.loads((tmp_path / "index.json").read_text(encoding="utf-8"))
    assert index["clips"]["HAPPY"] == {
        "file": "HAPPY.npz",
        "frames": 4,
        "video_id": "v1",
    }
    with pytest.raises(ClipNotFound):
        pack.get("SAD")


def keypoint_table(frame_numbers, fps):
    """spark/extract_keypoints.py 결과와 같은 열을 가진 표. 값에 frame 번호를 넣어 둔다."""
    rows = []
    for n in frame_numbers:
        row = {
            "frame": n,
            "fps": fps,
            "time_ms": round(n * 1000 / fps),
            "width": 640,
            "height": 480,
        }
        row.update({name: [float(n)] * width for name, width in FIELDS.items()})
        rows.append(row)
    return pd.DataFrame(rows)


def test_cut_clip_uses_row_positions_and_keeps_the_end_row():
    # frame 번호가 건너뛰어도(중복 프레임 제거) 구간은 frame 순으로 세운 줄 번호로 자른다
    table = keypoint_table([9, 0, 1, 2, 3, 4, 5, 8], fps=30.0).assign(
        left_hand=lambda d: [
            [] if n == 3 else v for n, v in zip(d["frame"], d["left_hand"])
        ]
    )
    arrays, info = build_pack.cut_clip(table, 2, 5)

    assert info == {"src_fps": 30.0, "src_frames": 4, "width": 640, "height": 480}
    assert arrays["pose"][:, 0].tolist() == [2, 3, 4, 5]
    assert arrays["pose"].shape == (4, 132)
    assert np.isnan(arrays["left_hand"][1]).all()  # 빈 목록은 못 잡은 프레임
    assert not np.isnan(arrays["right_hand"]).any()


def test_cut_clip_puts_a_frame_where_the_frame_number_skips():
    # frame 3이 빠진 영상: 4프레임이지만 시간은 5프레임 분량이다. 빈 자리는 앞뒤를 섞어 채운다
    arrays, info = build_pack.cut_clip(keypoint_table([1, 2, 4, 5], 30.0), None, None)

    assert info["src_frames"] == 4
    assert arrays["pose"][:, 0] == pytest.approx([1, 2, 3, 4, 5], abs=0.02)


def test_cut_clip_without_segment_keeps_all_and_resamples_other_fps():
    arrays, info = build_pack.cut_clip(keypoint_table(range(24), fps=23.98), None, None)

    assert info["src_fps"] == 23.98
    assert len(arrays["pose"]) == 30  # 1초 분량을 30프레임으로
    picked = arrays["pose"][:, 0].tolist()
    assert picked[0] == 0 and picked[-1] == 23
    assert picked == sorted(picked)


def test_to_even_fps_keeps_frames_that_are_already_on_time():
    values = {"pose": np.arange(5, dtype=float)[:, None]}
    out = build_pack.to_even_fps(values, [0, 33, 67, 100, 133])
    assert out["pose"][:, 0].tolist() == [0, 1, 2, 3, 4]  # 섞지 않고 그대로


def test_to_even_fps_uses_the_nearer_frame_when_one_side_is_missing():
    hand = np.array([[1.0], [np.nan], [5.0]])
    out = build_pack.to_even_fps({"left_hand": hand}, [0, 50, 100])
    # 33ms: 0ms(값 1)와 50ms(없음) 사이 → 가까운 50ms 쪽이라 없음. 67ms도 50ms가 더 가깝다
    assert np.isnan(out["left_hand"][1:3]).all()
    assert out["left_hand"][[0, 3], 0].tolist() == [1.0, 5.0]
    assert len(build_pack.to_even_fps({"pose": hand[:1]}, [0])["pose"]) == 1


def test_frame_times_falls_back_to_frame_numbers():
    table = keypoint_table([0, 1, 3], 30.0)
    assert build_pack.frame_times(table).tolist() == [0, 33, 100]
    table["time_ms"] = [0, 40, 40]  # 뒤로 가거나 멈춘 시각은 믿지 않는다
    assert build_pack.frame_times(table) == pytest.approx([0, 33.33, 100], abs=0.01)
    assert build_pack.frame_times(table.drop(columns="time_ms"))[-1] == 100


def test_cut_clip_fills_short_gaps_before_cutting():
    import fill_gaps

    table = keypoint_table(range(8), fps=30.0)
    for name in ("left_hand", "left_hand_world"):
        table[name] = [[] if n in (3, 4) else v for n, v in enumerate(table[name])]
    arrays, info = build_pack.cut_clip(table, 4, 6, fill_gaps.fill_video)

    assert info == {
        "src_fps": 30.0,
        "width": 640,
        "height": 480,
        "filled": 1,
        "dropped": 0,
        "src_frames": 3,
    }
    # 3~4번은 구간 밖 2번과 5번 사이를 시간 비율로 이은 값이다
    assert arrays["left_hand"][:, 0] == pytest.approx([4, 5, 6], abs=0.03)
    assert arrays["left_hand_world"][:, 0] == pytest.approx([4, 5, 6], abs=0.03)
    assert arrays["pose"][:, 0].tolist() == [4, 5, 6]


def raised_pose():
    """어깨 너비 160픽셀, 두 손목이 어깨보다 위에 있는 몸."""
    pose = np.zeros((33, 4))
    pose[11, :2], pose[12, :2] = (0.625, 0.5), (0.375, 0.5)
    pose[15, :2], pose[16, :2] = (0.7, 0.3), (0.3, 0.3)
    return list(pose.reshape(-1))


def gap_table(missing):
    """30fps 30프레임. 왼손이 missing 프레임에서만 안 잡히고 손은 계속 들고 있다."""
    table = keypoint_table(range(30), fps=30.0)
    table["pose"] = [raised_pose()] * len(table)
    for name in ("left_hand", "left_hand_world"):
        table[name] = [[] if n in missing else v for n, v in enumerate(table[name])]
    return table


def test_cut_clip_reports_long_gaps_it_did_not_fill():
    import fill_gaps

    # 5~16번(12프레임, 4번과 17번 사이 434ms)은 길어서 남고, 22~23번은 메워진다
    table = gap_table({*range(5, 17), 22, 23})
    arrays, info = build_pack.cut_clip(
        table, 2, 27, fill_gaps.fill_video, fill_gaps.long_gaps
    )

    assert info["filled"] == 2
    assert info["long_gaps"] == [
        {"hand": "left", "first_frame": 5, "last_frame": 16, "ms": 434}
    ]
    # 클립은 그대로 만들고 그 구간의 손은 비워 둔다
    assert len(arrays["pose"]) == 26
    assert np.isnan(arrays["left_hand"][3:15]).all()
    assert not np.isnan(arrays["left_hand"][[2, 15]]).any()
    # 끊김이 없으면 빈 목록
    _, info = build_pack.cut_clip(
        gap_table(set()), None, None, fill_gaps.fill_video, fill_gaps.long_gaps
    )
    assert info["long_gaps"] == []


def test_build_pack_main_warns_about_long_gaps_but_keeps_the_clip(tmp_path, capsys):
    keypoints, out = tmp_path / "kp", tmp_path / "pack"
    (keypoints / "BUY").mkdir(parents=True)
    gap_table(set(range(5, 17))).to_parquet(
        keypoints / "BUY" / "asl_citizen_v1.parquet"
    )
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "gloss,dataset,video_id,role\nBUY,asl_citizen,v1,motion_db\n", encoding="utf-8"
    )
    args = ["--manifest", manifest, "--keypoints", keypoints, "--out", out, *RAW_PACK]

    assert (
        build_pack.main([str(a) for a in args]) == 0
    )  # 알리기만 하고 실패로 끝내지 않는다
    printed = capsys.readouterr()
    assert "긴 끊김: BUY 왼손 434ms (프레임 5~16), 메우지 않음" in printed.err
    assert "긴 끊김이 남은 클립 1개" in printed.out
    assert PackClipStore(out).glosses() == {"BUY"}
    note = json.loads((out / "index.json").read_text(encoding="utf-8"))["clips"]["BUY"]
    assert note["long_gaps"] == [
        {"hand": "left", "first_frame": 5, "last_frame": 16, "ms": 434}
    ]


def test_build_pack_main_keeps_misplaced_hands_when_told_to(tmp_path):
    # 2번 프레임의 왼손이 오른쪽 몸 손목 위에 있다. WiLoR 손이면 맞게 잡힌 손이라 그대로 둔다
    table = keypoint_table(range(5), fps=30.0)
    pose = np.zeros((33, 4))
    pose[11, :2], pose[12, :2] = (0.625, 0.3), (0.375, 0.3)
    pose[15, :2], pose[16, :2] = (0.7, 0.5), (0.3, 0.5)
    table["pose"] = [list(pose.reshape(-1))] * len(table)

    def hand(wrist_x):
        points = np.tile([wrist_x, 0.5, 0.0], (21, 1))
        points[9, 1] = 0.4  # 손바닥 길이 0.1
        return list(points.reshape(-1))

    table["left_hand"] = [hand(0.3 if n == 2 else 0.7) for n in range(5)]
    table["right_hand"] = [hand(0.3)] * 5
    keypoints, out = tmp_path / "kp", tmp_path / "pack"
    (keypoints / "GROW").mkdir(parents=True)
    table.to_parquet(keypoints / "GROW" / "asl_citizen_v1.parquet")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "gloss,dataset,video_id,role\nGROW,asl_citizen,v1,motion_db\n", encoding="utf-8"
    )
    args = ["--manifest", manifest, "--keypoints", keypoints, "--out", out, *RAW_PACK]
    args = [str(a) for a in args]

    def built(*options):
        assert build_pack.main([*args, *options]) == 0
        index = json.loads((out / "index.json").read_text(encoding="utf-8"))
        note = index["clips"]["GROW"]
        frames = PackClipStore(out).get("GROW").frames
        return note["dropped"], note["filled"], frames[2]["left_hand"][0]

    assert built() == (1, 1, pytest.approx(0.7))  # 기본: 지우고 앞뒤로 다시 잇는다
    assert built("--keep-misplaced") == (0, 0, pytest.approx(0.3))


def test_build_pack_main_reads_only_motion_db_rows(tmp_path):
    keypoints, out = tmp_path / "kp", tmp_path / "pack"
    (keypoints / "HAPPY").mkdir(parents=True)
    keypoint_table(range(10), fps=30.0).to_parquet(
        keypoints / "HAPPY" / "asl_citizen_v1.parquet"
    )
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "gloss,dataset,video_id,role\n"
        "HAPPY,asl_citizen,v1,motion_db\n"
        "HAPPY,asl_citizen,v2,train_eval\n"
        "SAD,asl_citizen,v3,motion_db\n",
        encoding="utf-8",
    )
    segments = tmp_path / "segments.csv"
    segments.write_text(
        "gloss,dataset,video_id,start_frame,end_frame\nHAPPY,asl_citizen,v1,3,6\n",
        encoding="utf-8",
    )
    args = [
        "--manifest",
        manifest,
        "--keypoints",
        keypoints,
        "--segments",
        segments,
        "--out",
        out,
        *RAW_PACK,
    ]
    code = build_pack.main([str(a) for a in args])

    assert code == 1  # SAD의 키포인트 파일이 없다고 알린다
    pack = PackClipStore(out)
    assert pack.glosses() == {"HAPPY"}
    assert [f["pose"][0] for f in pack.get("HAPPY").frames] == [3, 4, 5, 6]
    note = json.loads((out / "index.json").read_text(encoding="utf-8"))["clips"][
        "HAPPY"
    ]
    assert note["src_frames"] == 4 and note["filled"] == 0 and note["trimmed"] is True
    assert (note["width"], note["height"]) == (640, 480)
    assert build_pack.main([*[str(a) for a in args], "--no-fill"]) == 1
    note = json.loads((out / "index.json").read_text(encoding="utf-8"))["clips"][
        "HAPPY"
    ]
    assert "filled" not in note


# --- 이어 붙이기 ---


def test_gap_is_six_frames_at_30fps():
    assert gap_frames(0.2, 30) == 6
    assert gap_frames(0.3, 30) == 9
    assert gap_frames(0, 30) == 0


def test_concatenate_leaves_empty_gap_between_words_only(pack):
    frames, segments = concatenate(
        [pack.get("SHINE"), pack.get("SMALL"), pack.get("STAR")], 6
    )

    assert segments == [
        {"gloss": "SHINE", "start_frame": 0, "end_frame": 46},
        {"gloss": "SMALL", "start_frame": 53, "end_frame": 101},
        {"gloss": "STAR", "start_frame": 108, "end_frame": 151},
    ]
    assert len(frames) == 152
    assert [i for i, f in enumerate(frames) if f is None] == [
        *range(47, 53),
        *range(102, 108),
    ]
    assert frames[0] is not None and frames[-1] is not None


# --- sign.gloss → sign.motion ---


def test_schema_example_becomes_valid_sign_motion(worker, store):
    message = json.loads((EXAMPLES / "sign.gloss.json").read_text(encoding="utf-8"))
    outcome = worker.handle(message)

    assert outcome.ok
    output = outcome.message
    worker.schema["sign.motion"].validate(output)
    assert output["source"] == "motion"
    assert output["trace_id"] == message["trace_id"]
    assert output["msg_id"] != message["msg_id"]
    payload = output["payload"]
    assert payload["fps"] == 30
    assert payload["sentence_type"] == message["payload"]["sentence_type"]
    assert payload["keypoints_key"] == f"motion:{message['trace_id']}"
    assert [s["gloss"] for s in payload["segments"]] == ["SHINE", "SMALL", "STAR"]

    document = json.loads(store.values[payload["keypoints_key"]])
    assert document["version"] == 0
    assert document["trace_id"] == message["trace_id"]
    assert document["coords"] == "mediapipe-raw"
    assert document["fps"] == 30
    assert document["frame_count"] == len(document["frames"]) == 152
    for segment in payload["segments"]:
        assert document["frames"][segment["start_frame"]] is not None
        assert document["frames"][segment["end_frame"]] is not None
    assert document["frames"][47] is None
    assert set(document["frames"][0]) == set(FIELDS)


def test_metrics_record_start_and_done(worker):
    outcome = worker.handle(words("OLD", "MAN"))

    for metric in outcome.metrics:
        worker.schema["metrics"].validate(metric)
        assert metric["trace_id"] == TRACE
    assert [m["payload"]["event"] for m in outcome.metrics] == ["start", "done"]
    done = outcome.metrics[-1]["payload"]
    assert done["stage"] == "motion"
    assert done["duration_ms"] >= 0
    assert done["extra"]["frames"] == 30 + 6 + 33
    assert done["extra"]["keypoints_bytes"] > 0


def test_fingerspell_is_skipped_and_recorded(worker):
    message = json.loads(
        (EXAMPLES / "sign.gloss.book.json").read_text(encoding="utf-8")
    )
    outcome = worker.handle(json.dumps(message).encode("utf-8"))

    assert outcome.ok
    assert [s["gloss"] for s in outcome.message["payload"]["segments"]] == [
        "OLD",
        "MAN",
    ]
    assert outcome.metrics[-1]["payload"]["extra"]["skipped_fingerspell"] == [
        "GEPPETTO"
    ]


def test_only_fingerspell_fails_without_retry(worker, store):
    outcome = worker.handle(gloss_message(("PINOCCHIO", "fingerspell")))

    assert not outcome.ok and outcome.error_type == "processing"
    worker.schema["dead.letter"].validate(outcome.message)
    assert outcome.message["payload"]["retry_count"] == 0
    assert [m["payload"]["event"] for m in outcome.metrics] == ["start", "fail"]
    assert store.values == {}


def test_word_without_motion_is_rejected(worker, store):
    outcome = worker.handle(words("SHINE", "RABBIT"))

    assert not outcome.ok and outcome.error_type == "schema_validation"
    failure = outcome.message
    worker.schema["dead.letter"].validate(failure)
    assert failure["source"] == "motion"
    assert failure["trace_id"] == TRACE
    payload = failure["payload"]
    assert "RABBIT" in payload["reason"]
    assert payload["original_topic"] == "sign.gloss"
    assert payload["original_trace_id"] == TRACE
    assert payload["failed_stage"] == "motion"
    assert payload["retry_count"] == 0
    assert json.loads(payload["original_message"])["trace_id"] == TRACE
    assert store.values == {}


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(source="server"),
        lambda m: m["payload"].update(signs=[]),
        lambda m: m["payload"]["signs"][0].update(gloss="shine"),
        lambda m: m["payload"].update(sentence_type="shout"),
        lambda m: m["payload"].update(start_ms=5, end_ms=1),
        lambda m: m.pop("trace_id"),
    ],
)
def test_bad_sign_gloss_goes_to_dead_letter(worker, change):
    message = words("SHINE")
    change(message)
    outcome = worker.handle(message)

    assert not outcome.ok and outcome.error_type == "schema_validation"
    worker.schema["dead.letter"].validate(outcome.message)
    original = outcome.message["payload"]["original_trace_id"]
    assert original == message.get("trace_id")
    assert outcome.message["trace_id"] == (original or outcome.message["trace_id"])


@pytest.mark.parametrize(
    "raw", [b"not json", b"\xff\xfe", b'{"payload": NaN}', b"[1, 2]", b""]
)
def test_unreadable_body_goes_to_dead_letter(worker, raw):
    outcome = worker.handle(raw)

    assert not outcome.ok and outcome.error_type == "schema_validation"
    worker.schema["dead.letter"].validate(outcome.message)
    assert outcome.message["payload"]["original_trace_id"] is None


def test_storage_failure_is_retried_three_times(pack):
    recovering = FlakyStore(failures=3)
    assert MotionWorker(pack, recovering).handle(words("SHINE")).ok
    assert recovering.calls == 4

    broken = FlakyStore(failures=99)
    worker = MotionWorker(pack, broken)
    outcome = worker.handle(words("SHINE"))
    assert not outcome.ok and outcome.error_type == "processing"
    assert broken.calls == 4
    worker.schema["dead.letter"].validate(outcome.message)
    assert outcome.message["payload"]["retry_count"] == 3
    assert "redis down" in outcome.message["payload"]["reason"]
    assert [m["payload"]["event"] for m in outcome.metrics] == ["start", "fail"]


def test_gap_seconds_can_be_changed(pack, store):
    outcome = MotionWorker(pack, store, gap_seconds=0.3).handle(words("OLD", "MAN"))
    assert outcome.message["payload"]["segments"][1]["start_frame"] == 30 + 9


# --- Redis 저장 ---


class FakeRedis:
    def __init__(self):
        self.calls = []

    def set(self, key, value, ex=None):
        self.calls.append((key, value, ex))


def test_redis_keystore_sets_json_with_ttl():
    client = FakeRedis()
    key, size = keystore.RedisKeyStore(client, ttl_seconds=60).put(
        "t1", {"frames": [None, {}]}
    )

    assert key == "motion:t1"
    [(saved_key, value, ttl)] = client.calls
    assert saved_key == "motion:t1" and ttl == 60
    assert json.loads(value) == {"frames": [None, {}]}
    assert size == len(value)
    assert keystore.DEFAULT_TTL_SECONDS == 86400


def test_nan_is_never_written_as_json():
    with pytest.raises(ValueError):
        keystore.encode({"frames": [{"pose": [float("nan")]}]})


# --- HTTP ---


def test_http_motion_and_health(worker, store):
    with TestClient(create_app(worker)) as client:
        assert client.get("/health").json() == {
            "status": "ok",
            "clips": len(LENGTHS),
            "coords": "mediapipe-raw",
        }

        ok = client.post("/motion", json=words("SHINE", "SMALL", "STAR"))
        assert ok.status_code == 200
        assert ok.json()["payload"]["keypoints_key"] in store.values

        bad = client.post("/motion", json=words("RABBIT"))
        assert bad.status_code == 422
        assert bad.json()["payload"]["error_type"] == "schema_validation"

        broken = client.post("/motion", content=b"{")
        assert broken.status_code == 422


def test_http_returns_503_when_storage_keeps_failing(pack):
    with TestClient(create_app(MotionWorker(pack, FlakyStore(failures=99)))) as client:
        response = client.post("/motion", json=words("SHINE"))
    assert response.status_code == 503
    assert response.json()["payload"]["error_type"] == "processing"
