from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from server.main import app
from server.routers import song_jobs


@pytest.fixture(autouse=True)
def media_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))
    monkeypatch.delenv("GLOSS_WORKER_URL", raising=False)
    return tmp_path


def add_line_videos(media_dir, *line_numbers):
    folder = media_dir / "songs" / "twinkle"
    folder.mkdir(parents=True, exist_ok=True)
    for line_no in line_numbers:
        (folder / f"{line_no}.mp4").write_bytes(f"line {line_no} video".encode())


def finished_job(client, monkeypatch):
    """동요를 접수하고 목업 처리 시간이 지난 뒤의 작업 상태를 돌려준다."""
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 10)
    created = client.post(
        "/songs", json={"url": "https://www.youtube.com/watch?v=abcdefghijk"}
    )
    assert created.status_code == 202
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 13)
    return client.get(f"/jobs/{created.json()['jobId']}").json()


def test_create_song_job_and_read_status():
    title = "동요 목업 테스트"

    with TestClient(app) as client:
        created = client.post(
            "/songs",
            json={
                "title": title,
                "url": "https://www.youtube.com/watch?v=abcdefghijk",
            },
        )
        assert created.status_code == 202

        ids = created.json()
        UUID(ids["jobId"])
        UUID(ids["traceId"])

        status = client.get(f"/jobs/{ids['jobId']}")

    assert status.status_code == 200
    assert status.json() == {
        "kind": "song",
        "status": "processing",
        "title": title,
        "startsIn": None,
        "delay": None,
        "error": None,
        "songId": None,
        "ready": [],
        "total": 6,
        "step": 0,
    }


def test_unknown_job_returns_404():
    with TestClient(app) as client:
        response = client.get("/jobs/unknown-job")

    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found"}


def test_non_youtube_url_is_rejected():
    with TestClient(app) as client:
        response = client.post(
            "/songs",
            json={"title": "테스트", "url": "https://example.com/song"},
        )

    assert response.status_code == 422


def test_song_job_fails_when_a_line_has_no_video(monkeypatch, media_dir):
    add_line_videos(media_dir, 1, 3, 4, 6)

    with TestClient(app) as client:
        job = finished_job(client, monkeypatch)

    assert job["status"] == "failed"
    assert job["error"] == "수어 영상이 없는 줄이 있어요: 2, 5번째 줄"
    assert job["ready"] == []
    assert job["songId"] is None


def test_finished_song_job_links_every_line_to_its_video(monkeypatch, media_dir):
    add_line_videos(media_dir, *range(1, 7))

    with TestClient(app) as client:
        job = finished_job(client, monkeypatch)
        song = client.get(f"/songs/{job['songId']}").json()
        videos = [client.get(clip["videoUrl"]) for clip in job["ready"]]

    assert (job["status"], job["startsIn"], job["error"]) == ("done", 0, None)
    assert job["total"] == len(job["ready"]) == len(song["lines"]) == 6
    assert job["step"] == song_jobs.SONG_STEP_COUNT - 1
    for index, (clip, line) in enumerate(zip(job["ready"], song["lines"], strict=True)):
        assert clip == {
            "index": index,
            "text": line["text"],
            "gloss": line["gloss"],
            "videoUrl": line["videoUrl"],
        }
    assert [video.content for video in videos] == [
        f"line {line_no} video".encode() for line_no in range(1, 7)
    ]


def test_song_list_shows_lines_in_order_before_videos_are_ready(media_dir):
    add_line_videos(media_dir, 2)

    with TestClient(app) as client:
        (song,) = client.get("/songs").json()
        detail = client.get("/songs/twinkle").json()

    assert detail == song
    assert song["titleKo"] == "반짝반짝 작은 별"
    starts = [line["t"] for line in song["lines"]]
    assert starts == sorted(set(starts))
    assert all(line["text"] and line["gloss"] for line in song["lines"])
    assert [line["videoUrl"] for line in song["lines"]] == [
        None,
        "http://testserver/media/songs/twinkle/2.mp4",
        None,
        None,
        None,
        None,
    ]


def test_line_video_supports_partial_download(media_dir):
    add_line_videos(media_dir, 1)

    with TestClient(app) as client:
        response = client.get(
            "/media/songs/twinkle/1.mp4", headers={"Range": "bytes=0-3"}
        )

    assert response.status_code == 206
    assert response.headers["content-type"] == "video/mp4"
    assert response.content == b"line"


@pytest.mark.parametrize(
    "path",
    [
        "/songs/unknown",
        "/media/songs/twinkle/2.mp4",
        "/media/songs/twinkle/99.mp4",
        "/media/songs/unknown/1.mp4",
        "/media/songs/%2E%2E/1.mp4",
        "/media/songs/..%5C..%5Csecret/1.mp4",
    ],
)
def test_unknown_song_or_missing_video_returns_404(media_dir, path):
    add_line_videos(media_dir, 1)
    (media_dir / "1.mp4").write_bytes(b"outside the songs folder")

    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == 404


def test_processing_step_advances_until_the_job_finishes(monkeypatch):
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 100)
    with TestClient(app) as client:
        created = client.post(
            "/songs",
            json={"url": "https://youtu.be/abcdefghijk"},
        )
        job_id = created.json()["jobId"]

        steps = []
        for now in (100, 101, 102):
            monkeypatch.setattr(song_jobs, "monotonic", lambda now=now: now)
            body = client.get(f"/jobs/{job_id}").json()
            assert body["status"] == "processing"
            assert body["total"] == 6
            steps.append(body["step"])

        monkeypatch.setattr(song_jobs, "monotonic", lambda: 130)
        finished = client.get(f"/jobs/{job_id}").json()

    assert steps == [0, 1, 2]
    assert finished["status"] != "processing"
    assert finished["step"] == 3


def test_current_step_stays_within_app_steps():
    assert song_jobs.current_step(0) == 0
    assert song_jobs.current_step(0.99) == 0
    assert song_jobs.current_step(2.5) == 2
    assert song_jobs.current_step(1_000) == song_jobs.SONG_STEP_COUNT - 1
