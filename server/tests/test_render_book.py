"""피노키오 쪽별 영상을 만드는 순서, 문장 잇기, 실패 처리를 확인한다."""

import shutil
import subprocess

import pytest

from server import render_book
from server.render_book import join_videos
from server.sign_pipeline import SignPipelineError


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "books" / "pinocchio"


@pytest.fixture
def fake_join(monkeypatch):
    """문장 영상을 그대로 붙인다. 진짜 ffmpeg는 아래 join_videos 테스트에서 쓴다."""

    def join(parts, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"".join(part.read_bytes() for part in parts))

    monkeypatch.setattr(render_book, "join_videos", join)
    monkeypatch.setattr(shutil, "which", lambda name: name)


def test_every_page_becomes_a_video(modules, fake_join, gloss_schema, folder, capsys):
    assert render_book.main([]) == 0

    assert {p.name for p in folder.iterdir()} == {f"{no}.mp4" for no in range(1, 19)}
    for gloss in modules.glosses:
        gloss_schema.validate(gloss)
    assert len({gloss["trace_id"] for gloss in modules.glosses}) == 60
    assert "18쪽 완성" in capsys.readouterr().out


def test_page_is_sent_sentence_by_sentence(modules, fake_join, folder):
    assert render_book.main(["--pages", "4", "10"]) == 0

    sent = [
        (g["payload"]["sentence_type"], [s["gloss"] for s in g["payload"]["signs"]])
        for g in modules.glosses
    ]
    assert sent[:5] == [
        ("negation", ["GEPPETTO", "NOT", "HAVE", "MONEY"]),
        ("statement", ["BUT", "HE", "BUY", "PINOCCHIO", "BOOK"]),
        ("statement", ["HE", "SAY", "GO", "SCHOOL"]),
        ("statement", ["WOMAN", "SAY"]),
        ("wh_question", ["YOUR", "MONEY", "WHERE"]),
    ]
    first = modules.glosses[0]["payload"]["signs"]
    assert [sign["type"] for sign in first] == ["fingerspell", "word", "word", "word"]
    assert (folder / "4.mp4").read_bytes() == modules.video * 3


def test_failed_page_keeps_the_old_video_and_others_continue(
    modules, fake_join, folder, capsys
):
    modules.bad_word = "BUY"  # 4쪽의 두 번째 문장에만 있다
    folder.mkdir(parents=True)
    (folder / "4.mp4").write_bytes(b"old video")

    assert render_book.main(["--pages", "3", "4", "5"]) == 1

    assert (folder / "4.mp4").read_bytes() == b"old video"
    assert {p.name for p in folder.iterdir()} == {"3.mp4", "4.mp4", "5.mp4"}
    out = capsys.readouterr().out
    assert "4쪽 실패 - 모션 워커: HTTP 422 BUY" in out
    assert "2번째 문장, trace_id" in out
    assert "2쪽 완성" in out and "실패한 쪽: 4" in out


def test_missing_ffmpeg_is_reported_before_any_work(modules, monkeypatch, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit):
        render_book.main([])
    assert "ffmpeg가 필요함" in capsys.readouterr().err
    assert modules.glosses == []


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")


def make_clip(path, frames, color):
    source = f"color={color}:size=64x48:rate=30"
    command = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", source]
    command += ["-frames:v", str(frames), "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(command, check=True)
    return path


def frame_colors(path):
    """프레임마다 가운데 점의 색 (R, G, B)."""
    command = ["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf", "crop=2:2"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(command, check=True, capture_output=True).stdout
    return [tuple(raw[i : i + 3]) for i in range(0, len(raw), 12)]


@needs_ffmpeg
def test_join_keeps_every_frame_in_order(tmp_path):
    parts = [
        make_clip(tmp_path / "1.mp4", 10, "red"),
        make_clip(tmp_path / "2.mp4", 15, "blue"),
    ]
    joined = tmp_path / "books" / "1.mp4"

    join_videos(parts, joined)

    colors = frame_colors(joined)
    assert len(colors) == 25
    assert all(red > 200 and blue < 50 for red, _, blue in colors[:10])
    assert all(red < 50 and blue > 200 for red, _, blue in colors[10:])
    assert [p.name for p in joined.parent.iterdir()] == ["1.mp4"]


@needs_ffmpeg
def test_join_failure_keeps_the_old_video(tmp_path):
    broken = tmp_path / "1.mp4"
    broken.write_bytes(b"not a video")
    old = tmp_path / "books" / "1.mp4"
    old.parent.mkdir()
    old.write_bytes(b"old video")

    with pytest.raises(SignPipelineError, match="^영상 잇기: "):
        join_videos([broken], old)

    assert old.read_bytes() == b"old video"
    assert [p.name for p in old.parent.iterdir()] == ["1.mp4"]
