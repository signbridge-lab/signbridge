"""가짜 모션 워커와 렌더러. 실제 HTTP로 띄워 영상 만드는 도구들을 시험한다."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from server import sign_pipeline

SCHEMAS = Path(__file__).resolve().parents[2] / "shared" / "schemas"


@pytest.fixture
def gloss_schema():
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
    """모션 워커와 렌더러 역할을 같이 한다. 받은 요청을 순서대로 남긴다."""

    video = b"\x00\x00\x00\x18ftypmp42 new video"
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
        self.wfile.write(data[:-5] if self.cut_video and data == self.video else data)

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
            return self.answer(200, self.video)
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
