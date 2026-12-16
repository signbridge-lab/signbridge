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

## 동화 라이브러리 목업

앱 연동 테스트용으로 동화 한 권(`tortoise-hare`)과 두 페이지를 반환한다.

| 요청 | 응답 |
| --- | --- |
| `GET /books` | 서가의 동화 목록 |
| `GET /books/tortoise-hare` | 앱 책 읽기 화면에서 사용하는 책 정보 |
| `GET /books/tortoise-hare/pages` | 페이지 번호순의 본문과 예시 글로스 |

책 ID가 없으면 HTTP 404를 반환한다. 수어 영상이 준비될 때까지
`videoUrl`은 `null`이다. 데이터는 서버에 고정되어 있으며 글로스는
응답 형태를 확인하기 위한 예시다. 실행 후 `http://127.0.0.1:8000/docs`에서
세 경로를 호출할 수 있다. 응답 필드는 [앱 API 제안](../app/API.md)을 따랐다.

## 팀 문서 QA 목업

`POST /qa`는 팀 검토용 API 초안이다. 요청 본문에 `question`을 전달한다.
질문은 앞뒤 공백을 제거한 뒤 1~1,000자로 검사한다. 근거가 있는 답변은
`answered`와 함께 출처를 제공하고, 근거가 부족하면 `not_found`와 빈 출처 목록을
반환한다. 두 정상 응답은 HTTP 200으로 반환된다. 질문이 없거나 길이 조건에 맞지
않으면 HTTP 422를 반환한다.

```json
{"question": "1차 프로토타입의 범위는 무엇인가요?"}
```

```json
{
  "status": "answered",
  "answer": "라이브러리 동화 1권을 책장 넘기며 수어로 재생하고 유튜브 동요 1곡을 재생합니다.",
  "sources": [{"source_path": "docs/GUIDE.md", "section_title": "일정과 마일스톤"}]
}
```

`팀 작업실의 의자는 몇 개인가요?`를 보내면 아래 응답을 확인할 수 있다.

```json
{"status": "not_found", "answer": "팀 문서에서 답을 찾지 못했습니다.", "sources": []}
```

검증할 때는 로컬에서만 목업을 켠다. 목업은 위에 정의한 질문 한 건에 고정 응답을
반환한다. 환경 변수를 설정하지 않은 서버에서 이 경로는 HTTP 503을 반환한다.
Windows PowerShell에서는 다음과 같이 실행한다.

```powershell
$env:SIGNBRIDGE_QA_MOCK = '1'
python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

HTTP 요청은 `http://127.0.0.1:8000/docs`에서 `POST /qa`를 열어 보낼 수 있다.
실제 모듈을 연결할 때는 `server.routers.qa.get_qa_answerer`에서 질문 문자열을
받아 답변과 출처를 반환하는 어댑터를 제공한다. 이종연님과 모듈 호출 형식 및 실패
처리 규칙을 맞춘 뒤 실제 검색에 연결한다. 시연 서버를 공개하기 전에는 팀 내부
인증과 호출 횟수 제한을 적용한다.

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

## Docker Compose로 개발 환경 실행

저장소 루트의 `.env`에 로컬 PostgreSQL 비밀번호 `POSTGRES_PASSWORD`를 설정한 뒤 실행한다.

```bash
docker compose up --build -d --wait
docker compose ps
```

| 서비스 | 개발 PC에서 접속 | Compose 내부에서 접속 |
| --- | --- | --- |
| FastAPI | `http://127.0.0.1:8000/health` | `server:8000` |
| Kafka | `localhost:9092` | `kafka:29092` |
| PostgreSQL | `localhost:5432` | `postgres:5432` |
| Redis | `localhost:6379` | `redis:6379` |

이 구성은 로컬 개발용이다. Compose는 각 서비스의 헬스체크를 수행하며 FastAPI의 `/health`는 기존 서버 프로세스 검사다. PostgreSQL 이미지에 pgvector가 들어 있으며, 실제 RAG DB의 확장 활성화와 테이블 정의는 별도 작업에서 한다. Kafka 토픽과 워커 연결도 후속 작업이다.

사용을 마치면 `docker compose stop`으로 서비스를 중지한다. Kafka와 PostgreSQL 데이터는 볼륨에 남는다.
