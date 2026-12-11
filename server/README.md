# server/ — 백엔드

- 담당: 신경호
- 하는 일: FastAPI 서버, 라이브러리·나만의 책 API, POST /qa, WebSocket `/ws/motion`
- 지침: [백엔드·통합 지침](../docs/guides/03-backend-integration.md)
- 비밀값은 환경 변수로만 전달한다.

## 로컬 실행

저장소 루트에서 실행한다.

```bash
python -m pip install -r server/requirements.txt
python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

`http://127.0.0.1:8000/health`에서 HTTP 200과 `{"status":"ok"}`를 확인한다. 이 경로는 FastAPI 프로세스가 HTTP 요청에 응답하는지만 확인한다. Kafka, PostgreSQL, Redis 연결 상태는 포함하지 않는다.

## 테스트

```bash
python -m pip install -r server/requirements-dev.txt
python -m pytest server/tests
```
