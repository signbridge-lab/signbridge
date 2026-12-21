from uuid import UUID

from fastapi.testclient import TestClient

from server.main import app
from server.routers import song_jobs


def test_create_song_job_and_read_status(monkeypatch):
    monkeypatch.delenv("SIGNBRIDGE_SONG_MOCK_VIDEO", raising=False)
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
        "error": None,
        "songId": None,
        "ready": [],
        "total": 1,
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


def test_failed_song_job_returns_reason(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNBRIDGE_SONG_MOCK_VIDEO", str(tmp_path / "missing.mp4"))
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 10)
    with TestClient(app) as client:
        created = client.post(
            "/songs",
            json={
                "title": "동요 실패 테스트",
                "url": "https://www.youtube.com/watch?v=abcdefghijk",
            },
        )
        assert created.status_code == 202
        job_id = created.json()["jobId"]

        monkeypatch.setattr(song_jobs, "monotonic", lambda: 13)
        status = client.get(f"/jobs/{job_id}")

    assert status.status_code == 200
    assert status.json()["status"] == "failed"
    assert status.json()["error"] == "목업 영상 파일을 찾을 수 없어요."
    assert status.json()["ready"] == []
    assert status.json()["songId"] is None


def test_ready_song_job_links_to_song_detail_and_video(monkeypatch, tmp_path):
    video_file = tmp_path / "mock.mp4"
    video_file.write_bytes(b"test fixture")
    monkeypatch.setenv("SIGNBRIDGE_SONG_MOCK_VIDEO", str(video_file))
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 10)
    with TestClient(app) as client:
        created = client.post(
            "/songs",
            json={
                "title": "동요 영상 준비 테스트",
                "url": "https://www.youtube.com/watch?v=abcdefghijk",
            },
        )
        assert created.status_code == 202
        job_id = created.json()["jobId"]

        pending = client.get(f"/jobs/{job_id}").json()
        assert pending["status"] == "processing"
        assert pending["ready"] == []
        assert pending["songId"] is None

        monkeypatch.setattr(song_jobs, "monotonic", lambda: 13)
        response = client.get(f"/jobs/{job_id}")
        assert response.status_code == 200
        result = response.json()
        assert result["status"] == "done"
        assert result["startsIn"] == 0
        assert result["error"] is None
        assert result["songId"] == "twinkle"
        assert result["total"] == 1
        assert result["step"] == song_jobs.SONG_STEP_COUNT - 1
        assert len(result["ready"]) == 1
        assert result["ready"][0]["index"] == 0
        assert result["ready"][0]["text"] == "Twinkle, twinkle, little star"
        assert result["ready"][0]["gloss"] == ["STAR", "TWINKLE", "SMALL"]

        detail = client.get(f"/songs/{result['songId']}")
        assert detail.status_code == 200
        assert client.get("/songs").json() == [detail.json()]
        assert client.get("/songs/unknown").status_code == 404
        url = result["ready"][0]["videoUrl"]
        first_line = detail.json()["lines"][0]
        assert first_line["videoUrl"] == url
        assert first_line["text"] == result["ready"][0]["text"]
        assert first_line["gloss"] == result["ready"][0]["gloss"]
        media = client.get(url, headers={"Range": "bytes=0-3"})
        assert media.status_code == 206
        assert media.headers["content-type"] == "video/mp4"
        assert media.content == b"test"


def test_processing_step_advances_with_elapsed_time(monkeypatch):
    monkeypatch.delenv("SIGNBRIDGE_SONG_MOCK_VIDEO", raising=False)
    monkeypatch.setattr(song_jobs, "monotonic", lambda: 100)
    with TestClient(app) as client:
        created = client.post(
            "/songs",
            json={"url": "https://youtu.be/abcdefghijk"},
        )
        job_id = created.json()["jobId"]

        steps = []
        for now in (100, 101, 102, 103, 130):
            monkeypatch.setattr(song_jobs, "monotonic", lambda now=now: now)
            body = client.get(f"/jobs/{job_id}").json()
            assert body["status"] == "processing"
            assert body["total"] == 1
            steps.append(body["step"])

    assert steps == [0, 1, 2, 3, 3]


def test_current_step_stays_within_app_steps():
    assert song_jobs.current_step(0) == 0
    assert song_jobs.current_step(0.99) == 0
    assert song_jobs.current_step(2.5) == 2
    assert song_jobs.current_step(1_000) == song_jobs.SONG_STEP_COUNT - 1
