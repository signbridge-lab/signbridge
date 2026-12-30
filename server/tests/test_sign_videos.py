import pytest
from fastapi.testclient import TestClient

from server.main import app
from server.routers import sign_videos

MP4 = b"\x00\x00\x00\x18ftypisom" + b"video"
HEADERS = {"Content-Type": "video/mp4"}


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNBRIDGE_SIGN_VIDEO_DIR", str(tmp_path / "videos"))
    return tmp_path / "videos"


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def saved_files(folder):
    return sorted(path.name for path in folder.glob("*")) if folder.exists() else []


def test_uploaded_video_is_served(client, folder):
    uploaded = client.put("/sign-videos/line-1", content=MP4, headers=HEADERS)

    assert uploaded.status_code == 200
    assert uploaded.json() == {
        "traceId": "line-1",
        "videoUrl": "http://testserver/sign-videos/line-1",
    }
    video = client.get(uploaded.json()["videoUrl"])
    assert video.content == MP4
    assert video.headers["content-type"] == "video/mp4"
    assert saved_files(folder) == ["line-1.mp4"]


def test_video_can_be_read_in_ranges(client):
    client.put("/sign-videos/line-1", content=MP4, headers=HEADERS)

    part = client.get("/sign-videos/line-1", headers={"Range": "bytes=4-7"})

    assert part.status_code == 206
    assert part.content == b"ftyp"


def test_uploading_again_replaces_the_video(client, folder):
    client.put("/sign-videos/line-1", content=MP4, headers=HEADERS)
    client.put("/sign-videos/line-1", content=MP4 + b"new", headers=HEADERS)

    assert client.get("/sign-videos/line-1").content == MP4 + b"new"
    assert saved_files(folder) == ["line-1.mp4"]


@pytest.mark.parametrize(
    ("content", "headers", "status"),
    [
        (MP4, {"Content-Type": "text/plain"}, 415),
        (b"not a video file", HEADERS, 422),
        (b"", HEADERS, 422),
        (MP4 + b"x" * 100, HEADERS, 413),
    ],
)
def test_bad_upload_keeps_the_previous_video(
    client, folder, monkeypatch, content, headers, status
):
    monkeypatch.setattr(sign_videos, "MAX_VIDEO_BYTES", 50)
    client.put("/sign-videos/line-1", content=MP4, headers=HEADERS)

    response = client.put("/sign-videos/line-1", content=content, headers=headers)

    assert response.status_code == status
    assert client.get("/sign-videos/line-1").content == MP4
    assert saved_files(folder) == ["line-1.mp4"]


@pytest.mark.parametrize("trace_id", ["..%2F..%2Fsecret", "a%2Fb", "%EB%AC%B8%EC%9E%A5"])
def test_any_trace_id_stays_inside_the_folder(client, folder, trace_id):
    url = f"/sign-videos/{trace_id}"

    uploaded = client.put(url, content=MP4, headers=HEADERS)

    assert uploaded.json()["videoUrl"] == f"http://testserver{url}"
    assert client.get(url).content == MP4
    assert saved_files(folder) == [f"{trace_id}.mp4"]
    assert saved_files(folder.parent) == ["videos"]


def test_too_long_trace_id_is_rejected(client):
    response = client.put(f"/sign-videos/{'a' * 201}", content=MP4, headers=HEADERS)

    assert response.status_code == 422


def test_unknown_video_returns_404(client):
    assert client.get("/sign-videos/unknown").status_code == 404


def test_default_folder_is_inside_the_media_folder(monkeypatch, tmp_path):
    monkeypatch.delenv("SIGNBRIDGE_SIGN_VIDEO_DIR")
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))

    assert sign_videos.sign_video_path("line-1") == tmp_path / "sign-videos/line-1.mp4"
