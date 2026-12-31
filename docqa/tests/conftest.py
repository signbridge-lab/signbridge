"""가짜 Ollama 서버. 실제 HTTP로 띄워 모델에 보내는 요청과 받은 답을 다루는 코드를 시험한다."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest


@pytest.fixture
def ollama(monkeypatch):
    """받은 요청을 requests에 모은다. reply를 바꾸면 규칙(system)을 보고 다른 답을 줄 수 있다."""

    class Handler(BaseHTTPRequestHandler):
        requests: list
        status = 200

        @staticmethod
        def reply(rules):
            return "1/22입니다.\n출처: docs/GUIDE.md · 일정"

        def do_POST(self):
            cls = type(self)
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            cls.requests.append((self.path, body))
            text = cls.reply(body["messages"][0]["content"])
            message = {"message": {"role": "assistant", "content": text}, "done": True}
            self.send_response(cls.status)
            self.end_headers()
            self.wfile.write(json.dumps(message).encode())

        def log_message(self, *args):
            pass

    Handler.requests = []
    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv("DOCQA_LLM_MODEL", "fake")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # 프록시를 거치면 연결되지 않는다
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    yield Handler
    server.shutdown()
    server.server_close()
