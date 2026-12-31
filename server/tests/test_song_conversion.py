"""POST /songs가 가사 줄마다 글로스 변환, 모션 워커, 렌더러를 부르는지 확인한다."""

from threading import Thread
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from server import song_conversion
from server.main import app
from server.routers import song_jobs
from server.song_conversion import Lyric, SongConversion

LINK = {"url": "https://youtu.be/abcdefghijk"}


@pytest.fixture
def client(modules, monkeypatch):
    monkeypatch.delenv("SIGNBRIDGE_SIGN_VIDEO_DIR", raising=False)
    with TestClient(app) as client:
        yield client


def convert(client):
    """TestClient는 뒤에서 도는 변환까지 끝난 다음에 돌아온다."""
    created = client.post("/songs", json=LINK)
    assert created.status_code == 202
    job_id = created.json()["jobId"]
    return job_id, client.get(f"/jobs/{job_id}").json()


def test_every_lyric_line_becomes_a_playable_video(client, modules, text_schema):
    job_id, job = convert(client)

    assert (job["status"], job["songId"], job["error"]) == ("done", job_id, None)
    assert (job["startsIn"], job["total"], job["step"]) == (0, 6, 3)
    assert job["delay"] >= 0
    song = client.get(f"/songs/{job_id}").json()
    assert [line["videoUrl"] for line in song["lines"]] == [
        clip["videoUrl"] for clip in job["ready"]
    ]
    for clip in job["ready"]:
        assert client.get(clip["videoUrl"]).content == modules.video
    # 앱에는 LLM이 만든 글로스가 보인다. 이름은 fs-로 적는다.
    assert job["ready"][1]["text"] == "How I wonder what you are!"
    assert job["ready"][1]["gloss"] == ["HOW", "fs-ANNA"]

    for text in modules.texts:
        text_schema.validate(text)
    first = modules.texts[0]["payload"]
    assert first == {
        "text": "Twinkle, twinkle, little star,",
        "start_ms": 7000,
        "end_ms": 12000,
    }
    # 문장마다 다른 trace_id가 가사에서 영상까지 그대로 간다
    traces = [text["trace_id"] for text in modules.texts]
    assert len(set(traces)) == 6
    assert traces == [gloss["trace_id"] for gloss in modules.glosses]
    assert traces == [render["motion"]["trace_id"] for render in modules.renders]
    assert modules.glosses[1]["payload"]["sentence_type"] == "wh_question"


def test_failed_line_is_left_out_so_the_app_can_play_to_the_end(client, modules):
    modules.bad_word = "LIKE"  # 4번째 줄에만 있다

    job_id, job = convert(client)

    assert (job["status"], job["total"], len(job["ready"])) == ("done", 6, 5)
    assert job["error"] == "수어로 바꾸지 못한 줄: 4번째 줄"
    lines = client.get(f"/songs/{job_id}").json()["lines"]
    assert "Like a diamond in the sky." not in [line["text"] for line in lines]
    assert all(line["videoUrl"] for line in lines)


@pytest.mark.parametrize("answer", [{}, [], {"trace_id": "다른 문장"}])
def test_song_fails_when_no_line_can_be_made(client, modules, monkeypatch, answer):
    monkeypatch.setattr(modules, "gloss_for", lambda self, text: answer)

    job_id, job = convert(client)

    assert (job["status"], job["songId"], job["ready"]) == ("failed", None, [])
    assert job["error"] == "수어로 바꾸지 못한 줄: 1, 2, 3, 4, 5, 6번째 줄"
    assert client.get(f"/songs/{job_id}").status_code == 404


def test_status_answers_while_the_song_is_being_made(client, modules, monkeypatch):
    monkeypatch.setattr(song_jobs, "conversions", {})
    modules.gloss_gate.clear()
    posting = Thread(target=client.post, args=("/songs",), kwargs={"json": LINK})
    posting.start()
    try:
        deadline = monotonic() + 5
        while not modules.texts and monotonic() < deadline:
            sleep(0.01)
        (job_id,) = song_jobs.conversions
        job = client.get(f"/jobs/{job_id}").json()
        song = client.get(f"/songs/{job_id}")
    finally:
        modules.gloss_gate.set()
        posting.join()

    assert (job["status"], job["step"], job["startsIn"]) == ("processing", 2, None)
    assert (job["ready"], job["songId"], song.status_code) == ([], None, 404)


def test_time_left_follows_the_pace_of_finished_lines(monkeypatch):
    now = 100.0
    monkeypatch.setattr(song_conversion, "monotonic", lambda: now)
    conversion = SongConversion([Lyric(str(no), "text", 0, 0) for no in range(6)])
    assert conversion.seconds_left() is None

    def finish_line(line_no, future):
        nonlocal now
        now += 10
        left.append(conversion.seconds_left())

    left = []
    monkeypatch.setattr(conversion, "_make_line", finish_line)
    monkeypatch.setattr(song_conversion, "request_gloss", lambda lyric: {})
    conversion.run()

    # 첫 줄이 끝나기 전에는 모르고, 그 뒤로는 줄마다 10초로 계산한 값에서 기다린 만큼 줄어든다
    assert left == [None, 40, 30, 20, 10, 1]
    assert conversion.seconds == 60
