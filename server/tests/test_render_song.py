"""가짜 모션 워커와 렌더러를 실제 HTTP로 띄워 연결 순서와 실패 처리를 확인한다."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
import redis
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from server import render_song, sign_pipeline
from server.render_song import seamless_start

SCHEMAS = Path(__file__).resolve().parents[2] / "shared" / "schemas"
VIDEO = b"\x00\x00\x00\x18ftypmp42 new video"


def gloss_validator():
    paths = [SCHEMAS / "envelope.schema.json", *(SCHEMAS / "topics").glob("*.json")]
    schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in paths}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    return Draft202012Validator(
        schemas["sign.gloss.schema.json"],
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


class FakeModules(BaseHTTPRequestHandler):
    """모션 워커와 렌더러 역할을 같이 한다. 줄 번호는 받은 순서로 센다."""

    glosses: list
    renders: list
    polls: int
    bad_word: str | None  # 이 단어가 든 문장은 모션 워커가 422로 거절한다
    render_error: str | None
    cut_video: bool

    def answer(self, status, body):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data[:-5] if self.cut_video and data == VIDEO else data)

    def do_POST(self):
        cls = type(self)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/render":
            cls.renders.append(body)
            return self.answer(202, {"status": "queued"})
        cls.glosses.append(body)
        if self.bad_word in [sign["gloss"] for sign in body["payload"]["signs"]]:
            reason = f"{self.bad_word}: 모션 DB에 없는 word 글로스"
            return self.answer(422, {"payload": {"reason": reason}})
        key = f"motion:{body['trace_id']}"
        return self.answer(
            200, {"trace_id": body["trace_id"], "payload": {"keypoints_key": key}}
        )

    def do_GET(self):
        cls = type(self)
        if self.path.endswith("/video"):
            return self.answer(200, VIDEO)
        cls.polls += 1
        if cls.polls % 2:
            return self.answer(200, {"status": "rendering"})
        if self.render_error:
            return self.answer(200, {"status": "failed", "reason": self.render_error})
        return self.answer(200, {"status": "done", "duration_ms": 4000})

    def log_message(self, *args):
        pass


@pytest.fixture
def modules(monkeypatch, tmp_path):
    class Handler(FakeModules):
        glosses, renders, polls = [], [], 0
        bad_word = render_error = None
        cut_video = False

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("MOTION_WORKER_URL", url)
    monkeypatch.setenv("AVATAR_RENDERER_URL", f"{url}/")
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setattr(sign_pipeline, "POLL_SECONDS", 0)
    monkeypatch.setattr(sign_pipeline, "read_keypoints", lambda key: {"key": key})
    yield Handler
    server.shutdown()
    server.server_close()


def videos(tmp_path):
    folder = tmp_path / "songs" / "twinkle"
    return {p.name: p.read_bytes() for p in folder.glob("*")}


def test_every_line_becomes_a_video(modules, tmp_path, capsys):
    assert render_song.main([]) == 0

    assert videos(tmp_path) == {f"{no}.mp4": VIDEO for no in range(1, 7)}
    schema = gloss_validator()
    for gloss in modules.glosses:
        schema.validate(gloss)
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
        f"{no}.mp4": b"old video" if no == 4 else VIDEO for no in range(1, 7)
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
