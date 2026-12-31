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

1차 콘텐츠인 동화 ‘피노키오’(`pinocchio`) 18쪽을 반환한다. 앱의 가짜 데이터와 책 ID·쪽수·본문이 같다.

| 요청 | 응답 |
| --- | --- |
| `GET /books` | 서가의 동화 목록 |
| `GET /books/pinocchio` | 앱 책 읽기 화면에서 사용하는 책 정보 |
| `GET /books/pinocchio/pages` | 페이지 번호순의 본문과 예시 글로스 |

책 ID가 없으면 HTTP 404를 반환한다. 실행 후 `http://127.0.0.1:8000/docs`에서 세 경로를
호출할 수 있다. 응답 필드는 [앱 API 제안](../app/API.md)을 따랐다.

책 내용은 `server/data/pinocchio.json`에 있다. 본문은
[피노키오 원고](../llm/vocab/texts/pinocchio.md), 글로스는
[어휘 점검표](../llm/vocab/coverage.csv)의 임시 추정이다. 원고 끝의 ‘The end.’는 앱과
같게 뺐다. LLM 워커의 글로스가 나오면 이 파일을 바꾸고 서버를 다시 켠다. Docker로
실행할 때는 이미지를 다시 만든다(`docker compose up --build`).

쪽마다 `sentences`에 문장별 글로스와 문장 종류를 적는다. 종류는 `sign.gloss`의
`sentence_type`과 같고, [형식 제안 7번](../shared/schemas/proposals/0002-sign-gloss-format.md)의
기준으로 정했다(부정 5개, 의문사 질문 1개, 나머지 평서). 앱에는 문장 글로스를 이은
`gloss`만 보낸다.

### 쪽별 수어 영상

영상 파일을 아래 위치에 넣으면 `GET /books/{id}/pages`의 `videoUrl`에 재생 주소가
들어간다. 파일이 없는 쪽은 `null`이고, 앱은 ‘수어 영상 준비 중’을 표시한다.
서버를 다시 켤 필요는 없다.

```text
server/media/books/<책 ID>/<쪽 번호>.mp4
예: server/media/books/pinocchio/1.mp4
```

- 형식은 앱 API 제안과 같은 MP4(H.264, 소리 없음)다.
- 영상은 `GET /media/books/{id}/{쪽 번호}.mp4`로 제공한다. 등록된 책의 영상만
  내보내고, 구간 요청(HTTP Range)을 지원한다.
- 다른 폴더를 쓰려면 `SIGNBRIDGE_MEDIA_DIR`에 그 경로를 지정한다. 직접 실행할 때는
  셸 환경에, Compose로 실행할 때는 저장소 루트의 `.env`에 넣는다.
- `server/media/`의 영상은 `.gitignore`와 `.dockerignore`로 저장소와 이미지에서
  제외한다. Compose는 이 폴더를 읽기 전용으로 컨테이너에 연결한다.

### 실제 모듈로 쪽별 영상 만들기

문장마다 모션 워커, Redis, 렌더러를 차례로 불러 영상을 만들고, 쪽 단위로 이어 위 폴더에 넣는다.
문장을 잇는 데 ffmpeg가 필요하다. 준비와 환경 변수는 아래
[동요 줄별 영상](#실제-모듈로-줄별-영상-만들기)과 같다.

```bash
python -m server.render_book               # 18쪽 모두
python -m server.render_book --pages 4 10  # 4쪽과 10쪽만 다시
```

- 부정·질문 표정은 메시지 하나 전체에 걸린다. 옆 문장까지 번지지 않게 문장마다 따로 만든다.
- 문장 사이에는 손을 내렸다가 다시 올린다. 렌더러가 문장 앞뒤에 붙이는 동작이다.
- 한 문장이라도 실패하면 그 쪽의 영상은 바꾸지 않고, 이유를 적은 뒤 다음 쪽으로 넘어간다.
- 이름(지문자)은 모션 워커에 동작이 들어올 때까지 영상에서 빠진다.

## 완성된 수어 영상 받기

렌더러가 문장 하나의 영상을 완성하면 서버에 올리고, 서버는 앱이 재생할 주소로 내보낸다.

| 요청 | 동작 |
| --- | --- |
| `PUT /sign-videos/{trace_id}` | 본문의 MP4를 저장하고 `traceId`와 재생 주소 `videoUrl`을 반환한다 |
| `GET /sign-videos/{trace_id}` | 저장한 영상을 내보낸다. 구간 요청(HTTP Range)을 지원한다 |

렌더러를 켤 때 `AVATAR_UPLOAD_URL`을 `http://<서버 주소>:8000/sign-videos/{trace_id}`로
지정한다([avatar/README.md](../avatar/README.md)). 다른 컴퓨터의 렌더러가 올리려면 서버를
[같은 Wi-Fi에 열어야 한다](#같은-wi-fi에서-androidpi-연결).

- 같은 `trace_id`로 다시 올리면 새 영상으로 바꾼다. 렌더러가 재시도해도 결과가 같다.
- 다 받은 뒤에 저장하므로 받는 중이거나 끊긴 영상은 앱에 나가지 않는다.
- `Content-Type`이 `video/mp4`가 아니면 415, MP4가 아니거나 `trace_id`가 너무 길면 422,
  50MB를 넘으면 413을 반환한다.
- 직접 실행하면 `server/media/sign-videos/`에, Compose로 실행하면 `sign-videos` 볼륨에
  저장한다. 미리 만든 책·동요 영상 폴더는 읽기 전용으로 유지한다.
- 저장한 영상은 자동으로 지우지 않는다. 보관 기간은 저장 기능을 만들 때 정한다.
- 인증이 없어 서버에 접속할 수 있으면 누구나 올릴 수 있다. AWS에 공개하기 전에 렌더러만
  올릴 수 있게 막는다.

동요의 줄은 [앱의 동요 요청](#앱의-동요-요청을-실제-모듈로-처리하기)에서 이 영상과 연결한다. 책의 쪽과
연결하는 것은 나만의 책을 저장할 때 구현한다.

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

## 단계별 처리 시간

영상을 만들 때마다 문장의 `trace_id`와 함께 모션 만들기와 렌더링에 걸린 시간을 남긴다.
쌓인 기록은 아래 명령으로 표로 만든다.

```bash
python -m server.stage_times
```

- 기록은 올라온 영상과 같은 폴더의 `stage-times.jsonl`에 쌓인다. 한 줄이 `metrics` 메시지
  하나와 같은 모양이라, Kafka로 바꾼 뒤에는 보내는 곳만 바꾼다.
- 처음부터 다시 재려면 이 파일을 지운다. 여러 컴퓨터의 기록이 섞이면 비교할 수 없다.
- 모션 시간에는 키포인트를 받는 시간이, 렌더링 시간에는 렌더러의 순서를 기다린 시간이 들어 있다.
- 기록에 실패해도 영상은 계속 만든다.

## 입력 메시지 정리

`server.text_normalization.to_text_clean`은 공유 JSON 스키마로 검사한
`input.raw` 메시지를 `text.clean` 형식으로 변환하는 함수다. 음성·자막은
아래처럼 정리하고, 카메라 payload는 그대로 전달한다. 원본 `trace_id`와
시간 구간은 유지하고 서버가 만든 메시지에 새 `msg_id`를 붙인다. 글자나 숫자가
없는 문장(`♪`, `...`)과 시작이 종료보다 늦은 구간은 함수가 오류로 반환한다(`ValueError`).
서버 호출부는 정규화 중 `ValueError`가 발생하면 실패 이유를 기록하고
`dead.letter`로 보낸다. 실제 발행은 서버 호출 경로와 Kafka를 연결할 때 구현한다.

| 정리하는 것 | 예 |
| --- | --- |
| 둥근 따옴표를 곧은 따옴표로 | `“Where’s”` → `"Where's"` |
| 줄임표, 붙은 글자, 전각 글자를 보통 글자로 | `…` → `...`, `ﬁsh` → `fish` |
| 보이지 않는 글자를 지우고 공백은 한 칸으로 | `little   star` → `little star` |

숫자(`3` → `three`)는 바꾸지 않는다. 글로스 규칙과 맞물려 박은서님과 정한 뒤 넣는다.

## 동요 요청·진행 상태 목업

앱이 보내는 유튜브 링크를 `POST /songs`에 접수하고 HTTP 202와 `jobId`, `traceId`를
반환한다. 본문에는 `url`이 필요하고 `title`은 선택이다. 앱은 `GET /jobs/{jobId}`로
상태를 조회한다. 등록되지 않은 작업 ID는 HTTP 404를 반환한다.

곡은 1차 콘텐츠인 ‘반짝반짝 작은 별’ 첫 절 6줄이고, 어떤 링크를 보내도 같은 곡을 반환한다.
가사 줄마다 수어 영상 파일을 하나씩 아래 위치에 넣는다. 서버를 다시 켤 필요는 없다.

```text
server/media/songs/<곡 ID>/<줄 번호>.mp4
예: server/media/songs/twinkle/1.mp4부터 6.mp4까지
```

- 6줄의 영상이 모두 있으면 접수 3초 뒤 `done` 상태와 `songId`, `ready` 항목 6개를 반환한다.
  앱의 ‘지금 보기’가 열리면 `GET /songs/twinkle`에서 곡 상세를 확인할 수 있다.
- 영상이 없는 줄이 있으면 3초 뒤 `failed`와 빠진 줄 번호를 반환한다. 앱은 영상이 없는
  줄에서 다음 줄로 넘어가지 못하므로 일부만 준비된 곡은 완료로 보지 않는다.
- `GET /songs`와 `GET /songs/twinkle`은 영상이 없어도 가사와 글로스를 반환한다. 영상이 없는
  줄의 `videoUrl`은 `null`이다.
- 영상 형식, 구간 요청, `SIGNBRIDGE_MEDIA_DIR` 설정은 위의 쪽별 수어 영상과 같다.
- 진행 응답에는 앱 처리 중 화면용 `total`(전체 줄 수 6)과 `step`(지금 단계 번호, 0부터)이
  있다. `step`은 접수 뒤 1초마다 0→1→2→3으로 오르고 3(영상 만들기)에서 멈춘다.
  앱의 동요 단계는 소리 받기, 가사 듣기, 글로스, 영상 만들기 4개다.
- `ready` 항목은 `app/API.md`와 같은 `{ index, text, gloss, videoUrl }` 모양이다. `index`는 0부터,
  영상 파일의 줄 번호는 1부터 센다.
- 곡 내용은 `server/data/twinkle.json`에 있다. 가사는
  [작은별 원고](../llm/vocab/texts/twinkle-twinkle-little-star.md), 글로스는
  [어휘 점검표](../llm/vocab/coverage.csv)의 임시 추정이다. 시작 시각(`t`)과 길이(`duration`)는
  앱의 가짜 데이터와 같은 임시 값이라 Whisper 결과가 나오면 바꾼다.
- 앱의 `EXPO_PUBLIC_API_URL`을 앱에서 도달할 수 있는 서버 주소로 설정한다. Expo Web을
  테스트할 때는 `http://localhost:8081`에서 연다([웹 화면 연결](#독서대웹-화면-연결)).

### 실제 모듈로 줄별 영상 만들기

모션 워커, Redis, 렌더러를 차례로 불러 6줄의 영상을 만들고 위 폴더에 넣는다. 서버는 꺼져 있어도 된다.

1. Redis를 켠다: `docker compose up -d --wait redis`
2. 모션 워커를 8001번에 켠다([motion/README.md](../motion/README.md)). `REDIS_URL`을 꼭 지정한다.
3. 렌더러를 8002번에 켠다([avatar/README.md](../avatar/README.md)).
4. 저장소 루트에서 실행한다.

```bash
python -m pip install -r server/requirements.txt
python -m server.render_song            # 6줄 모두
python -m server.render_song --lines 3  # 3번째 줄만 다시
```

다른 컴퓨터에 있는 모듈을 부르려면 셸 환경에 주소를 지정한다. 비워 두면 이 컴퓨터를 부른다.

| 환경 변수 | 기본값 |
| --- | --- |
| `MOTION_WORKER_URL` | `http://127.0.0.1:8001` |
| `AVATAR_RENDERER_URL` | `http://127.0.0.1:8002` |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` (모션 워커와 같은 Redis) |

- 줄마다 모션 시간, 렌더링 시간, 영상 길이를 적는다. 6줄을 한 번에 만들면, 멈추지 않고 이어 보려면
  몇 초 뒤에 재생을 시작해야 하는지도 계산한다. 음성 인식과 번역 시간은 들어 있지 않다.
- 실패한 줄은 이유와 `trace_id`를 적고 다음 줄로 넘어간다. 전에 만든 영상은 지우지 않는다.
- 문장 하나를 영상으로 만드는 부분은 `server/sign_pipeline.py`에 있다. 메시지 모양은
  `shared/schemas`의 `sign.gloss`와 같다.
- 키포인트는 메모리로만 전달한다. 파일로 저장하지 않는다.
- 문장 종류는 모두 평서문(`statement`)으로 보낸다.

### 앱의 동요 요청을 실제 모듈로 처리하기

`GLOSS_WORKER_URL`을 지정하고 서버를 켜면 `POST /songs`가 목업 대신 실제 모듈을 부른다. 비워 두면
위의 목업 그대로다.

```text
가사 한 줄(text.clean) → 글로스 변환 POST /gloss → 모션 워커 → 렌더러 → 영상 저장 → 앱
```

위 [1–3번 모듈](#실제-모듈로-줄별-영상-만들기)과 글로스 변환을 켠 뒤 같은 셸 환경에서 서버를 켠다.

```bash
export GLOSS_WORKER_URL=http://127.0.0.1:8004  # 실제 주소는 글로스 변환 담당과 정한다
export REDIS_URL=redis://127.0.0.1:6379/0
python -m uvicorn server.main:app --port 8000
```

- 접수하면 바로 202를 반환하고 뒤에서 만든다. 앞 줄의 영상을 만드는 동안 다음 줄의 글로스를 미리 받는다.
- 모든 줄이 끝나면 `done`과 `songId`를 반환한다. 앱은 지금처럼 `GET /songs/{songId}`로 재생한다.
  `startsIn`은 끝날 때까지 남은 시간의 짐작이고 첫 줄이 끝난 뒤부터 나온다. `delay`는 접수한 뒤
  볼 수 있을 때까지 걸린 초다.
- 실패한 줄은 곡에서 빼고 `error`에 줄 번호를 적는다. 앱이 영상 없는 줄에서 멈추지 않게 하기 위해서다.
  모든 줄이 실패하면 `failed`다. 이유와 `trace_id`는 서버 로그에 남는다.
- 문장마다 다른 `trace_id`를 가사에서 영상까지 그대로 쓴다. 영상은
  [완성된 수어 영상 받기](#완성된-수어-영상-받기)와 같은 곳에 저장한다.
- 아직 가사 인식(Whisper)과 연결하지 않아 어떤 링크를 보내도 ‘작은 별’ 가사 6줄로 만든다.
- Compose로 켠 서버에는 이 주소들을 넘기지 않는다. 모션 워커를 어느 컴퓨터에서 켤지 정한 뒤 추가한다.

작업 정보는 로컬 프로세스 메모리에 유지되어 서버를 다시 켜면 사라진다. 등록한 링크는 검증에만 사용한다.
동요 음원 다운로드, 가사 추출 및 Kafka 연결은 후속 작업이다.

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
| Chroma | `http://127.0.0.1:8003` | `chroma:8000` |

이 구성은 로컬 개발용이다. Compose는 각 서비스의 헬스체크를 수행하며 FastAPI의 `/health`는 기존 서버 프로세스 검사다. PostgreSQL에는 아래 절차로 RAG 저장소를 초기화한다.

### 같은 Wi-Fi에서 Android·Pi 연결

FastAPI는 기본적으로 개발 PC의 `127.0.0.1:8000`에서만 접근할 수 있다.
시연 때는 `SIGNBRIDGE_SERVER_BIND_IP`에 노트북의 시연 Wi-Fi IPv4 주소를
지정하고 Compose를 실행한다. 아래 주소는 예시다.

macOS·Linux

```bash
SIGNBRIDGE_SERVER_BIND_IP=192.168.1.45 docker compose up --build -d --wait
```

Windows PowerShell

```powershell
$env:SIGNBRIDGE_SERVER_BIND_IP = '192.168.1.45'
docker compose up --build -d --wait
```

같은 Wi-Fi에 연결된 기기에서 `http://192.168.1.45:8000/health`가 HTTP 200을
반환하는지 확인한다. Expo 앱의 `EXPO_PUBLIC_API_URL`과 Pi의 HTTP API 기본
주소에도 같은 서버 주소를 사용한다. Kafka·PostgreSQL·Redis의 호스트 포트는
계속 `127.0.0.1`에 묶인다.

기본 접속으로 복구하려면 `SIGNBRIDGE_SERVER_BIND_IP` 설정을 해제한 뒤
`docker compose up -d --wait server`를 실행한다. PowerShell에서 위 예시대로
설정했다면 `Remove-Item Env:SIGNBRIDGE_SERVER_BIND_IP`로 해제한다.

### 시연 전에 영상 점검하기

서버를 켠 뒤 앱이 보여 줄 영상(피노키오 18쪽, 작은 별 6줄)을 모두 받아 재생할 수 있는지 확인한다.
빠지거나 끊긴 영상이 있으면 번호와 이유, 다시 만드는 명령을 적고 종료 코드 1로 끝난다.

```bash
python -m server.check_demo                                    # 이 컴퓨터의 서버
python -m server.check_demo --server http://192.168.1.45:8000  # 휴대폰·독서대가 쓰는 주소
```

- 시연장에서는 휴대폰이 쓰는 주소로 실행한다. 같은 Wi-Fi의 다른 컴퓨터에서 실행하면 방화벽 문제도 찾는다.
- 파일 형식(MP4, H.264)과 길이, 끝까지 받아지는지를 확인한다. 수어 동작이 맞는지는 눈으로 확인해야 한다.

### 독서대·웹 화면 연결

독서대 화면과 Expo 웹은 브라우저에서 열리고 서버와 주소가 다르다. 브라우저는 서버가
허용한 주소의 화면에만 응답을 넘겨주므로(CORS), 서버에 화면 주소를 등록해야 한다.
설치형 앱(APK)에는 이 제한이 없다.

- 기본으로 독서대(`http://localhost:8080`)와 Expo 웹(`http://localhost:8081`)을 허용한다.
- 화면을 다른 주소에서 열면 `SIGNBRIDGE_WEB_ORIGINS`에 쉼표로 구분해 적는다. 적은 값이
  기본값을 대신하므로 계속 쓸 주소도 함께 적는다.
  예: `http://192.168.1.45:8080,http://localhost:8080`
- 직접 실행할 때는 셸 환경에, Compose로 실행할 때는 저장소 루트의 `.env`에 넣는다.
- 모든 주소를 허용하는 `*`는 쓰지 않는다.


사용을 마치면 `docker compose stop`으로 서비스를 중지한다. Kafka와 PostgreSQL 데이터는 볼륨에 남는다.

## RAG 저장소 초기화

번역 지식 베이스는 PostgreSQL(pgvector)의 `gloss_kb` 테이블을 사용한다. 팀 문서 검색은
[Chroma](#문서-qa용-chroma)를 사용하며, 전체 구성은
[팀 지침 · RAG 파이프라인](../docs/GUIDE.md#rag-파이프라인)에 있다.

| 테이블 | 저장하는 내용 | 적재 기준 |
| --- | --- | --- |
| `gloss_kb` | 사전 항목, 글로스 규칙, 영어→글로스 예문. 원본을 찾을 수 있는 경로 또는 출처를 `source_ref`에 기록하고, 품사·글로스 목록 등 종류별 필드는 `metadata`에 저장한다. | 같은 `(embedding_model, entry_id)`는 갱신한다. |

PostgreSQL 컨테이너를 시작하고, 저장소 루트에서 아래 명령을 실행한다. 입력하는
벡터 차원은 팀이 선택한 공유 임베딩 모델의 출력 길이다. 예시로 쓸 차원을 임의로
운영 테이블에 적용하지 않도록 실행 시 직접 받는다. 벡터 차원은 초기화 시
고정되며, 같은 차원으로 다시 실행해도 기존 행을 유지한다.

팀 공유 임베딩 모델은 `intfloat/multilingual-e5-small`, 차원은 `384`다. 번역 RAG와 문서 QA가
같은 모델을 쓰며, 아래 명령의 차원에 `384`를 입력한다. 비교 결과는
[임베딩 PoC](../llm/embedding_poc/README.md)에 있다. 이 모델은 저장할 글 앞에 `passage: `,
검색 질문 앞에 `query: `를 붙여 벡터로 만든다.

Windows PowerShell:

```powershell
docker compose up -d --wait postgres
$ragDimensions = [int](Read-Host '공유 임베딩 차원')
$ragDbUser = if ($env:POSTGRES_USER) { $env:POSTGRES_USER } else { 'signbridge' }
$ragDbName = if ($env:POSTGRES_DB) { $env:POSTGRES_DB } else { 'signbridge' }
Get-Content -Raw -LiteralPath .\server\db\001_rag_storage.sql |
    docker compose exec -T postgres psql -X -U $ragDbUser -d $ragDbName -v "embedding_dimensions=$ragDimensions"
if ($LASTEXITCODE -ne 0) { throw 'RAG 저장소 초기화 실패' }
Get-Content -Raw -LiteralPath .\server\db\check_rag_storage.sql |
    docker compose exec -T postgres psql -X -U $ragDbUser -d $ragDbName
if ($LASTEXITCODE -ne 0) { throw 'RAG 저장소 검증 실패' }
```

맥·리눅스(bash, zsh)에서는 첫 줄의 `차원`을 숫자로 바꿔 실행한다. 바꾸지 않으면 정수 변환 오류로 멈춘다.

```bash
rag_dimensions='차원'
rag_db_user="${POSTGRES_USER:-signbridge}"
rag_db_name="${POSTGRES_DB:-signbridge}"
docker compose up -d --wait postgres &&
docker compose exec -T postgres psql -X -U "$rag_db_user" -d "$rag_db_name" -v "embedding_dimensions=$rag_dimensions" < server/db/001_rag_storage.sql &&
docker compose exec -T postgres psql -X -U "$rag_db_user" -d "$rag_db_name" < server/db/check_rag_storage.sql
```

두 예시 모두 DB 사용자와 이름을 현재 셸에서 가져오며, 설정하지 않으면
Compose 기본값을 사용한다. 값이 `.env`에만 있다면 해당 사용자와 DB 이름을
사용자·이름 변수에 직접 지정한다.

### 검색

검색할 때는 질의 벡터를 만든 것과 동일한 `embedding_model`만 필터링하고
`embedding <=> 질의 벡터`의 오름차순으로 정렬한다. 번역 예문이나 규칙만 필요하면
`kind`도 필터링한다. 점검 SQL은 임시 행을 넣어 검색 순서, 출처와 재적재,
잘못된 벡터 길이 거절을 확인하고 테스트 행을 롤백한다. 모델 변경으로 벡터 차원이
달라지면 재임베딩과 별도 마이그레이션이 필요하다.

예상 행 수가 수백–수천 개라 지금은 벡터 인덱스 없이 검색한다. 행이 많아져 검색이 느려지면 HNSW 인덱스를 추가한다.

## 문서 QA용 Chroma

팀 문서 조각은 Chroma의 `doc_chunks` 컬렉션에 저장한다. 데이터는 `chroma-data` 볼륨에 남아
컨테이너를 다시 만들어도 유지된다.

```bash
docker compose up -d --wait chroma
```

`docker compose ps chroma`에서 `healthy`를 확인한다. 개발 PC에서는 `127.0.0.1:8003`,
Compose의 다른 서비스에서는 `chroma:8000`으로 접속한다. 인증이 없으므로 외부에 공개하지 않는다.

색인 코드(`docqa/`)는 아래 규칙을 따른다.

| 항목 | 규칙 |
| --- | --- |
| 임베딩 | 번역 RAG와 같은 모델로 만든 384차원 벡터를 직접 넣는다. Chroma 기본 모델도 384차원이라 잘못 써도 오류가 나지 않으므로 `embedding_function=None`으로 끈다. |
| 거리 | 기본값이 L2이므로 컬렉션을 만들 때 `cosine`을 지정한다. |
| 메타데이터 | 조각마다 `source_path`, `chunk_no`, `section_title`을 넣는다. 컬렉션에는 `embedding_model`을 적는다. |
| 재색인 | 새 컬렉션(`doc_chunks_next`)에 전부 색인한 뒤 이름을 바꿔 교체한다. 쓰던 컬렉션은 되돌리기용으로 `doc_chunks_prev`에 하나만 남긴다. 문서마다 지우고 넣으면 교체하는 동안 새 내용과 옛 내용이 섞여 검색된다. |
| 교체 기준 | 질문 30개 평가 기준을 넘을 때만 교체한다. 질문이 준비되기 전에는 문서 수와 조각 수를 확인한다. |

이전 초기화 SQL로 PostgreSQL에 만든 `doc_chunks` 테이블은 더 이상 쓰지 않는다. 자동으로
지워지지 않으므로 필요하면 아래 명령으로 지운다. DB 사용자와 이름을 바꿨다면 그 값을 쓴다.

```bash
docker compose exec postgres psql -U signbridge -d signbridge -c "DROP TABLE IF EXISTS public.doc_chunks"
```
