import pytest
from fastapi.testclient import TestClient

from server.check_demo import check, main, video_seconds
from server.main import app


def box(name: bytes, body: bytes) -> bytes:
    return (len(body) + 8).to_bytes(4) + name + body


def mp4(*, version: int = 0, ticks: int = 1000, duration: int = 6600, codec=b"avc1"):
    """화면 없이 재생 정보만 넣은 가장 작은 MP4."""
    if version == 1:
        times = bytes(16) + ticks.to_bytes(4) + duration.to_bytes(8)
    else:
        times = bytes(8) + ticks.to_bytes(4) + duration.to_bytes(4)
    header = box(b"mvhd", bytes([version, 0, 0, 0]) + times)
    movie = box(b"moov", header + box(b"trak", codec))
    return box(b"ftyp", b"isom0000") + movie + box(b"mdat", bytes(100))


@pytest.fixture
def media(monkeypatch, tmp_path):
    """피노키오 18쪽과 작은 별 6줄의 영상이 모두 있는 폴더."""
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))
    for folder, count in (("books/pinocchio", 18), ("songs/twinkle", 6)):
        (tmp_path / folder).mkdir(parents=True)
        for number in range(1, count + 1):
            (tmp_path / folder / f"{number}.mp4").write_bytes(mp4())
    return tmp_path


def get(url: str) -> bytes:
    """실행 중인 서버 대신 앱을 바로 부른다."""
    response = TestClient(app).get(url)
    if response.is_error:
        raise OSError(response.status_code)
    return response.content


@pytest.mark.parametrize("version", [0, 1])
def test_reads_video_length(version):
    assert video_seconds(mp4(version=version)) == 6.6


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "MP4 파일이 아님"),
        (b"<html>not a video</html>", "MP4 파일이 아님"),
        (mp4()[:-1], "중간에 끊김"),
        (box(b"ftyp", b"isom0000"), "재생 정보가 없음"),
        (mp4(codec=b"mp4v"), "H.264 영상이 아님"),
        (mp4(duration=0), "길이가 0초"),
        (mp4(ticks=0), "길이가 0초"),
    ],
)
def test_explains_why_a_video_cannot_play(data, reason):
    with pytest.raises(ValueError, match=reason):
        video_seconds(data)


def test_passes_when_every_video_plays(media, capsys):
    assert check("http://testserver/", get)

    printed = capsys.readouterr().out
    assert "피노키오: 18쪽 중 18쪽 준비됨 (영상 119초" in printed
    assert "6줄 중 6줄 준비됨 (영상 40초" in printed
    assert "시연할 영상이 모두 준비됨" in printed


def test_lists_problems_and_commands_to_fix_them(media, capsys):
    (media / "books/pinocchio/7.mp4").unlink()
    (media / "books/pinocchio/12.mp4").write_bytes(mp4()[:-1])
    (media / "songs/twinkle/3.mp4").write_bytes(b"not a video")

    assert not check("http://testserver", get)

    printed = capsys.readouterr().out
    assert "18쪽 중 16쪽 준비됨" in printed
    assert "- 7쪽: 영상 없음" in printed
    assert "- 12쪽: 파일이 중간에 끊김" in printed
    assert "- 3줄: MP4 파일이 아님" in printed
    assert "python -m server.render_book --pages 7 12" in printed
    assert "python -m server.render_song --lines 3" in printed


def test_reports_videos_the_server_cannot_send(media, capsys):
    def broken(url):
        if url.endswith("/5.mp4"):
            raise OSError("timed out")
        return get(url)

    assert not check("http://testserver", broken)
    assert "- 5쪽: 받지 못함 (timed out)" in capsys.readouterr().out


def test_explains_when_the_server_is_off(capsys):
    assert main(["--server", "http://127.0.0.1:1"]) == 1
    assert "서버가 켜져 있는지" in capsys.readouterr().out
