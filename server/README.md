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

## 입력 메시지 정리

`server.text_normalization.to_text_clean`은 공유 JSON 스키마로 검사한
`input.raw` 메시지를 `text.clean` 형식으로 변환하는 함수다. 음성·자막은
공백을 정리하고, 카메라 payload는 그대로 전달한다. 원본 `trace_id`와
시간 구간은 유지하고 서버가 만든 메시지에 새 `msg_id`를 붙인다. 빈 문장과
시작이 종료보다 늦은 구간은 함수가 오류로 반환한다(`ValueError`).
서버 호출부는 정규화 중 `ValueError`가 발생하면 실패 이유를 기록하고
`dead.letter`로 보낸다. 실제 발행은 서버 호출 경로와 Kafka를 연결할 때 구현한다.

## 테스트

```bash
python -m pip install -r server/requirements-dev.txt
python -m pytest server/tests
```
