"""'작은 별' 줄별 영상을 만드는 순서와 실패 처리를 확인한다."""

import pytest
import redis

from server import render_song, sign_pipeline
from server.render_song import seamless_start


def videos(tmp_path):
    folder = tmp_path / "songs" / "twinkle"
    return {p.name: p.read_bytes() for p in folder.glob("*")}


def test_every_line_becomes_a_video(modules, gloss_schema, tmp_path, capsys):
    assert render_song.main([]) == 0

    assert videos(tmp_path) == {f"{no}.mp4": modules.video for no in range(1, 7)}
    for gloss in modules.glosses:
        gloss_schema.validate(gloss)
    first, last = modules.glosses[0]["payload"], modules.glosses[-1]["payload"]
    assert [sign["gloss"] for sign in first["signs"]] == [
        "SHINE",
        "SHINE",
        "SMALL",
        "STAR",
    ]
    assert (first["start_ms"], first["end_ms"]) == (7000, 12000)
    assert (last["start_ms"], last["end_ms"]) == (32000, 134000)
    assert len({gloss["trace_id"] for gloss in modules.glosses}) == 6
    # 렌더러는 모션 워커의 답과 그 문장의 Redis 키포인트를 받는다
    for gloss, render in zip(modules.glosses, modules.renders, strict=True):
        assert render["motion"]["trace_id"] == gloss["trace_id"]
        assert render["keypoints"] == {"key": f"motion:{gloss['trace_id']}"}
    out = capsys.readouterr().out
    assert "6줄 완성" in out
    assert "이어 보려면" in out


def test_failed_line_keeps_the_old_video_and_others_continue(modules, tmp_path, capsys):
    modules.bad_word = "DIAMOND"  # 4번째 줄에만 있다
    old = tmp_path / "songs" / "twinkle" / "4.mp4"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old video")

    assert render_song.main([]) == 1

    assert videos(tmp_path) == {
        f"{no}.mp4": b"old video" if no == 4 else modules.video for no in range(1, 7)
    }
    out = capsys.readouterr().out
    assert "4번째 줄 실패 - 모션 워커: HTTP 422 DIAMOND" in out
    assert "1줄 실패: 4" in out


def test_only_the_chosen_lines_are_made(modules, tmp_path):
    assert render_song.main(["--lines", "3", "5"]) == 0
    assert set(videos(tmp_path)) == {"3.mp4", "5.mp4"}


def test_render_failure_is_reported(modules, tmp_path, capsys):
    modules.render_error = "OSError: disk full"
    assert render_song.main(["--lines", "1"]) == 1
    assert videos(tmp_path) == {}
    assert "렌더러: OSError: disk full" in capsys.readouterr().out


def test_cut_download_leaves_no_file(modules, tmp_path, capsys):
    modules.cut_video = True
    assert render_song.main(["--lines", "1"]) == 1
    assert videos(tmp_path) == {}
    assert "전송이 중간에 끊김" in capsys.readouterr().out


class FakeRedis:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def get(self, key):
        return b'{"frames": []}' if key == "motion:a" else None


def test_keypoints_come_from_redis(monkeypatch):
    monkeypatch.setattr(redis.Redis, "from_url", lambda url, **options: FakeRedis())
    assert sign_pipeline.read_keypoints("motion:a") == {"frames": []}
    with pytest.raises(sign_pipeline.SignPipelineError, match="REDIS_URL이 같은지"):
        sign_pipeline.read_keypoints("motion:b")


def test_redis_that_is_not_running_is_reported(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    with pytest.raises(sign_pipeline.SignPipelineError, match="^Redis: "):
        sign_pipeline.read_keypoints("motion:a")


def test_worker_that_is_not_running_is_reported(modules, monkeypatch, capsys):
    monkeypatch.setenv("MOTION_WORKER_URL", "http://127.0.0.1:1")
    assert render_song.main(["--lines", "1"]) == 1
    assert "http://127.0.0.1:1/motion에 연결할 수 없음" in capsys.readouterr().out


def test_seamless_start_waits_for_the_slowest_line():
    # 10초마다 4초짜리 영상이 완성되면 세 번째가 30초에 필요하므로 22초 뒤에 시작해야 한다
    assert seamless_start([10, 20, 30], [4, 4, 4]) == 22
    # 재생보다 빨리 만들면 첫 영상이 나오자마자 시작할 수 있다
    assert seamless_start([3, 5, 7], [4, 4, 4]) == 3
