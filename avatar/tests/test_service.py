"""HTTP 주소, 다시 시도, 업로드, 실제 MP4 만들기."""

import json
import os
import subprocess
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from avatar.renderer.app import create_app
from avatar.renderer.keypoints import read_motion
from avatar.renderer.service import RenderQueue, video_name
from avatar.tests.fake_person import TRACE, frame, hand, sentence

WORD = [("UP", [frame(right=(np.array([0.2, 0.35, -0.05]), hand()))] * 6)]


class FakeRenderer:
    def __init__(self, failures=0, gate=None):
        self.failures, self.gate, self.calls = failures, gate, 0

    def render(self, motion, path):
        self.calls += 1
        if self.gate:
            self.gate.wait(5)
        if self.calls <= self.failures:
            raise RuntimeError("그리기 실패")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"mp4")
        return motion.frame_count


def client(tmp_path, renderer, **options):
    return TestClient(
        create_app(
            lambda: RenderQueue(lambda: renderer, tmp_path, retry_wait=0, **options)
        )
    )


def body():
    motion, keypoints = sentence(WORD)
    return {"motion": motion, "keypoints": keypoints}


def finish(http, trace_id=TRACE):
    for _ in range(200):
        job = http.get(f"/render/{trace_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError("끝나지 않음")


def test_render_and_upload(tmp_path):
    sent = []
    options = {
        "upload_url": "http://server/videos/{trace_id}",
        "upload": lambda *args: sent.append(args),
    }
    with client(tmp_path, FakeRenderer(), **options) as http:
        answer = http.post("/render", json=body())
        assert answer.status_code == 202
        assert answer.json()["trace_id"] == TRACE
        job = finish(http)
        assert job["status"] == "done" and job["uploaded"]
        assert job["duration_ms"] == 200
        assert http.get(f"/render/{TRACE}/video").content == b"mp4"
    assert sent == [(f"http://server/videos/{TRACE}", tmp_path / f"{TRACE}.mp4", TRACE)]


@pytest.mark.parametrize(("failures", "status"), [(3, "done"), (4, "failed")])
def test_three_retries(tmp_path, failures, status):
    renderer = FakeRenderer(failures)
    with client(tmp_path, renderer) as http:
        http.post("/render", json=body())
        job = finish(http)
        assert job["status"] == status and job["retry_count"] == 3
        if status == "failed":
            assert job["error_type"] == "processing" and "그리기 실패" in job["reason"]
            assert http.get(f"/render/{TRACE}/video").status_code == 404


def test_failed_upload_does_not_render_again(tmp_path):
    def broken(*_):
        raise OSError("서버 꺼짐")

    renderer = FakeRenderer()
    options = {"upload_url": "http://server/{trace_id}", "upload": broken}
    with client(tmp_path, renderer, **options) as http:
        http.post("/render", json=body())
        job = finish(http)
    assert job["status"] == "failed" and "서버 꺼짐" in job["reason"]
    assert renderer.calls == 1


def test_same_sentence_twice_at_once_is_refused(tmp_path):
    gate = threading.Event()
    with client(tmp_path, FakeRenderer(gate=gate)) as http:
        assert http.post("/render", json=body()).status_code == 202
        assert http.post("/render", json=body()).status_code == 409
        gate.set()
        finish(http)
        assert http.post("/render", json=body()).status_code == 202


def test_invalid_message_is_422(tmp_path):
    wrong = body()
    del wrong["motion"]["payload"]["fps"]
    with client(tmp_path, FakeRenderer()) as http:
        answer = http.post("/render", json=wrong)
        assert answer.status_code == 422
        assert answer.json()["error_type"] == "schema_validation"
        assert http.get(f"/render/{TRACE}").status_code == 404


def test_trace_id_cannot_leave_the_folder(tmp_path):
    assert "/" not in video_name("../../etc/passwd")
    assert (tmp_path / video_name("..")).parent == tmp_path


def test_upload_address_needs_a_place_for_the_trace_id(tmp_path):
    with pytest.raises(ValueError, match="trace_id"):
        RenderQueue(FakeRenderer, tmp_path, "http://server/videos")


@pytest.fixture(scope="module")
def renderer():
    from avatar.renderer.pipeline import Renderer

    try:
        made = Renderer()
    except Exception as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"OpenGL 3.3을 쓸 수 없음: {error}")
    yield made
    made.stage.close()


def test_real_video(tmp_path, renderer):
    motion = read_motion(*sentence(WORD))
    path = tmp_path / "up.mp4"
    frames = renderer.render(motion, path)
    command = [
        "ffprobe",
        "-v",
        "error",
        "-count_frames",
        "-show_streams",
        "-of",
        "json",
    ]
    streams = json.loads(subprocess.check_output([*command, str(path)]))["streams"]
    assert [s["codec_name"] for s in streams] == ["h264"]  # 소리 없음
    assert streams[0]["pix_fmt"] == "yuv420p"
    assert int(streams[0]["nb_read_frames"]) == frames == 34
    assert [p.name for p in tmp_path.iterdir()] == ["up.mp4"]


def test_picture_shows_the_doll(renderer):
    from avatar.renderer.pipeline import perform
    from avatar.renderer.stage import HEIGHT, WIDTH

    motion = read_motion(*sentence(WORD))
    done = perform(renderer.doll, renderer.retarget, motion)
    raw = renderer.picture(done, 17)
    picture = np.frombuffer(raw, "u1").reshape(HEIGHT, WIDTH, 3).astype(int)
    corner, chest = picture[5, 5], picture[560, 540]
    assert np.ptp(corner) < 10 and corner.mean() > 90  # 회색 배경
    assert chest[2] > chest[0] and chest.mean() < 90  # 남색 옷


def test_failed_video_leaves_nothing(tmp_path):
    from avatar.renderer.video import write_video

    def broken():
        yield b"\0" * 100
        raise RuntimeError("중간에 멈춤")

    with pytest.raises(RuntimeError, match="중간에"):
        write_video(tmp_path / "x.mp4", broken())
    assert list(tmp_path.iterdir()) == []
