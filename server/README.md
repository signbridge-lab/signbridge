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
