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

## 입력 메시지 정리

`server.text_normalization.to_text_clean`은 공유 JSON 스키마로 검사한
`input.raw` 메시지를 `text.clean` 형식으로 변환하는 함수다. 음성·자막은
공백을 정리하고, 카메라 payload는 그대로 전달한다. 원본 `trace_id`와
시간 구간은 유지하고 서버가 만든 메시지에 새 `msg_id`를 붙인다. 빈 문장과
시작이 종료보다 늦은 구간은 함수가 오류로 반환한다(`ValueError`).
서버 호출부는 정규화 중 `ValueError`가 발생하면 실패 이유를 기록하고
`dead.letter`로 보낸다. 실제 발행은 서버 호출 경로와 Kafka를 연결할 때 구현한다.

## 동요 요청·진행 상태 목업

앱이 보내는 유튜브 링크를 `POST /songs`에 접수하고 HTTP 202와 `jobId`, `traceId`를
반환한다. 본문에는 `url`이 필요하고 `title`은 선택이다. 앱은 `GET /jobs/{jobId}`로
상태를 조회한다. 등록되지 않은 작업 ID는 HTTP 404를 반환한다.

로컬 서버를 실행하기 전에 브라우저가 재생할 수 있는 자체 테스트용 MP4 경로를 셸에 지정한다.
Windows PowerShell 예시

```powershell
$env:SIGNBRIDGE_SONG_MOCK_VIDEO = 'C:/path/to/test-clip.mp4'
python -m uvicorn server.main:app --host 127.0.0.1 --port 8000
```

- 설정한 파일이 있으면 접수 3초 뒤 `done` 상태와 `songId`, 첫 `ready` 항목을 반환한다.
  앱의 ‘지금 보기’가 열리면 `GET /songs/{songId}`에서 곡 상세를 확인할 수 있다.
  `GET /songs`는 샘플 곡을 노출하며 상태와 상세 응답은 같은 영상 URL을 제공한다.
- 설정한 파일이 없으면 3초 뒤 `failed`와 이유를 반환한다. 환경 변수를 생략하면
  준비 대기 상태를 확인할 수 있고 곡 목록은 빈 배열을 반환한다.
- 앱의 `EXPO_PUBLIC_API_URL`을 앱에서 도달할 수 있는 서버 주소로 설정한다. Expo Web을
  테스트할 때는 같은 출처로 API와 웹 빌드를 제공하거나 개발 프록시를 사용한다.

작업 정보는 로컬 프로세스 메모리에 유지된다. 등록한 링크는 검증에만 사용한다.
곡과 영상은 연결 테스트용이며 실제 동요 음원 다운로드, 가사 추출, 번역 및 Kafka 연결은 후속 작업이다.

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
