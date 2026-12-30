# 신경호 — 백엔드·통합 지침

[← 팀 지침](../GUIDE.md) · [AI 프롬프트](../prompts/03-backend-integration.md) · [이전: 박은서](02-audio-llm.md) · [다음: 황유민](04-motion-ml.md)

> 원본: [수어프로젝트 지침서](../수어프로젝트_지침서.md) 4장. 이 문서는 원본을 바로 따라 할 수 있게 옮긴 것이고, 내용이 다르면 원본이 기준이다.
> 시작 전에 팀 지침의 [공통 규칙](../GUIDE.md#공통-규칙)(메시지 형식·토픽·GitHub·보안)을 먼저 읽는다.

## 한눈에 보기

| 항목 | 내용 |
| --- | --- |
| 담당 폴더 | `server/`, `pipeline/`, `docqa/`(문서 QA 봇), `docker-compose.yml` |
| 내가 쓰는(발행) 곳 | `text.clean`, `metrics`, `dead.letter`, WebSocket `/ws/motion` |
| 내가 읽는(구독) 곳 | `input.raw`, `sign.motion`, `metrics`, `dead.letter` |

**내가 맡은 필수 항목 (2/5까지 완료)**

- Kafka 이벤트 버스: 모든 모듈이 토픽으로 연결, 워커 재시작 후 메시지 재처리 시연
- 성능 평가(박은서와): 단계별 처리 시간 표(렌더링 시간 별도), 재생 시작 지연
- 핵심 파이프라인 중 서버·Kafka 연결
- RAG 파이프라인 중 팀 문서 QA 봇(색인·CLI·`POST /qa`·출처 표시, 텔레그램 봇은 2/10~2/12), 문서 QA LLM 서버(RunPod·Ollama), 저장소(pgvector `gloss_kb`, Chroma `doc_chunks`). 질문 30개 평가는 이종연. 자세한 내용은 팀 지침의 [RAG 파이프라인](../GUIDE.md#rag-파이프라인)

---

## 1. 역할 요약

모든 모듈을 하나로 잇는 서버와 Kafka 파이프라인을 만들고 운영하며, 동화 라이브러리·나만의 책 저장과 유튜브 링크 입력 API를 만든다. 매주 통합(develop → main), 코드 리뷰(김형준과 요일별 분담), AWS 배포, 처리 시간 측정, 예외 처리, 보안을 맡는다. 팀 문서 RAG QA 봇과 LLM 서버(RunPod·Ollama)도 맡고, RAG용 pgvector 표와 문서 QA API(`POST /qa`)를 서버에 둔다(팀 지침 [RAG 파이프라인](../GUIDE.md#rag-파이프라인)).

## 2. H/W

| 장비 | 용도 | 비고 |
| --- | --- | --- |
| 개인 노트북 | 로컬 Docker Compose 개발 | Kafka·DB를 함께 띄우므로 메모리 여유 필요 |
| AWS EC2 (`t3.large`, 메모리 8GB) | 통합 서버·시연 환경 | 월 한도 $20, AWS Budgets 알림 $15, 시연·시험할 때만 켜기(월 80시간 약 $11.46). 비용표에 기록. 렌더링은 하지 않는다 |

## 3. S/W

| 구분 | 기술 |
| --- | --- |
| 서버 | FastAPI, Uvicorn, WebSocket |
| 메시징 | Apache Kafka (KRaft 모드), confluent-kafka |
| 데이터 | PostgreSQL + pgvector, Chroma, Redis |
| 문서 QA | LangChain, Chroma(대안 FAISS), `multilingual-e5-small`, Ollama(RunPod GPU, 동시 요청이 늘면 vLLM 검토) |
| 실행·배포 | Docker, Docker Compose, AWS EC2 |
| 품질·CI | GitHub Actions(ruff, pytest, JSON 스키마 검증, Docker 빌드) |
| 보안 | .env + GitHub Secrets, secret scanning, Dependabot |

## 4. 모듈 아키텍처

```mermaid
flowchart LR
    subgraph MSG[메시지 흐름]
        A1["input.raw 구독<br/>카메라·음성·자막"] --> A2["정규화<br/>text.clean 발행"] --> A3["sign.motion 구독<br/>모션 워커 결과"] --> A4["WebSocket<br/>아바타로 전송"]
    end
    subgraph OPS[운영·배포]
        B1["Docker Compose<br/>Kafka·DB·Redis"] --> B2["GitHub Actions<br/>CI·스키마 검증"] --> B3["AWS EC2<br/>배포·예산 알림"] --> B4["metrics 수집<br/>단계별 처리 시간"]
    end
    B1 --> A1
```

1차 프로토타입(1/22)까지는 Kafka 없이 직접 호출로 같은 흐름을 만든다.

## 5. 날짜별 할 일

- [ ] **12/29~12/31**: GitHub 레포 세팅(폴더, 브랜치 보호, CODEOWNERS, PR·이슈 템플릿), JSON 스키마 초안(김형준과)
- [ ] **1/4~1/8**: FastAPI 뼈대, Kafka·PostgreSQL·Redis를 Docker Compose로 로컬 구성, CI 워크플로
- [ ] **1/6~1/15**: Kafka 토픽 6개(`dead.letter` 포함) 생성(토픽만 준비, 1차까지 실제 요청은 HTTP 직접 호출)
- [ ] **1/11~1/15**: 목업 데이터 API(파트별 테스트용), 문장 정규화 로직, pgvector 확장과 `gloss_kb` 표, Chroma 저장소(docker compose에 추가), 팀 문서 수집·청크·임베딩·Chroma 색인(1/6~1/15), 문서 QA LLM 서버(RunPod·Ollama) 구축과 두 모델 측정
- [ ] **1/18~1/22**: 1차 프로토타입 통합 주도(동화 1권 + 동요 1곡, 직접 호출), 최소 라이브러리 API(`GET /books`, `GET /books/{id}/pages`)와 `POST /songs`, 문서 QA 봇 CLI 1차(검색·답변·출처), `v0.4` 태그(1/22)
- [ ] **1/25~1/29**: 실제 요청 경로를 직접 호출에서 Kafka로 전환, 라이브러리·나만의 책 저장 API, 문서 QA 봇을 `POST /qa`에 연결, WebSocket 게이트웨이(`sign.motion` → 아바타), AWS 최초 배포
- [ ] **2/1~2/5**: 워커 재시작 후 메시지 재처리 시연 준비, `metrics` 수집, 텔레그램 즉시 알림 기준값 정하기, Redis 캐싱
- [ ] **2/10~2/19**: 텔레그램 봇(질문 연결, 매일 요약, 즉시 알림, 2/10~2/12), 단계별 처리 시간 표 작성, 안정화, `v1.0` 태그, (선택) 프롬프트 인젝션 방어
- [ ] **2/19~2/23**: AWS 시연 환경 점검, 장애 대비 로컬 백업 환경

## 6. 입출력 인터페이스

- **입력**: `input.raw` (카메라·음성·자막), `sign.motion`, `metrics`
- **출력**: `text.clean` (정규화된 문장), WebSocket으로 아바타에 모션 전달
- **API (예시)**: `GET /books` 라이브러리·나만의 책 목록, `GET /books/{id}/pages` 페이지별 수어 영상, `POST /songs` 유튜브 링크 입력, `POST /subtitles` 자막 업로드, `POST /audio` 오디오 파일 업로드, `POST /qa` 팀 문서 질문(답변 + 출처), `GET /health`, `WS /ws/motion`

## 7. 세부 구현 가이드

1. **Docker Compose 구성**: `kafka`(KRaft 모드, Zookeeper 없음), `postgres`(pgvector 포함 이미지), `redis`, `server`, 각 워커를 서비스로 두고 `docker compose up` 한 번으로 뜨게 한다.
2. **토픽 설계**: 토픽 6개(`dead.letter` 포함)를 생성 스크립트로 만든다. LLM 워커를 여러 개 띄울 수 있도록 `text.clean`은 파티션을 여러 개로 둔다.
3. **메시지 처리 규칙**: 컨슈머 그룹 이름을 `<모듈>-group`으로 통일하고, 처리 후 커밋해 재시작 시 재처리되게 한다. 중복은 처리한 `msg_id`를 Redis에 24시간 저장해 두고 이미 있으면 건너뛰는 방식으로 걸러낸다.
4. **FastAPI 구조**: `routers/`, `schemas/`(공유 스키마로 생성), `services/`로 나누고 `GET /health`를 둔다.
5. **정규화**: 공백·특수문자 정리, 숫자·날짜 표기 통일, 문장 분리 재확인 후 입력의 `trace_id`를 유지해 `text.clean`에 발행한다. 독서대가 보낸 OCR 텍스트(`type: ocr_text`)도 다른 텍스트처럼 정규화한다(`start_ms`·`end_ms` = 0, [도서관 수어 독서대](../GUIDE.md#도서관-수어-독서대)). 선택 옵션인 저신뢰 크롭(`type: image_text`)만 그대로 `text.clean`에 넘겨 LLM 워커가 읽는다. 독서대 화면은 앱과 같은 영상 API를 쓰므로 독서대 전용 API는 필요할 때만 이종연과 합의해 추가한다.
6. **WebSocket 게이트웨이**: `sign.motion`을 구독해 `/ws/motion`에 연결된 클라이언트(김형준의 아바타)에게 전달한다. 프레임별 키포인트는 Kafka 메시지 한도(1MB)를 넘을 수 있으므로 Redis에 `motion:<trace_id>` 키로 저장하고, 메시지에는 키만 싣는다.
7. **직접 호출 → Kafka**: 1차 프로토타입(1/22)까지는 같은 인터페이스를 HTTP 호출로 구현하고, 최종 단계(1/25~)에 전송 부분만 Kafka 어댑터로 교체한다.
8. **처리 시간 측정**: 각 단계가 `metrics`에 `trace_id`와 시각을 남기면, 단계별 차이를 계산해 문장당 처리 시간 표를 만든다. 아바타가 모션을 받기까지를 파이프라인 처리 시간으로, 렌더링 시간은 따로 적고, 입력부터 재생 시작까지의 지연(목표 60초)을 함께 보고한다.
9. **CI**: GitHub Actions에서 ruff, pytest, JSON 스키마 검증, Docker 빌드를 돌리고, 실패하면 병합을 막는다.
10. **AWS 배포**: EC2 보안 그룹은 필요한 포트만 열고(SSH는 팀 IP로 제한), Kafka·DB 포트는 외부에 열지 않는다. AWS Budgets 알림을 설정한다.
11. **코드 리뷰 기준**: 스키마 준수, 비밀 정보 포함 여부, 예외 처리, 테스트 유무, README 갱신을 확인한다.
12. **리뷰 분담**: 월·수·금은 신경호, 화·목은 김형준이 기본 리뷰어를 맡아 리뷰가 한 사람에게 쌓이지 않게 한다.
13. **예외 처리**
    - **처리 실패 메시지**: 3번 재시도 후에도 실패하면 `dead.letter` 토픽으로 보내고 파이프라인은 멈추지 않는다.
    - **형식이 틀린 메시지**: 스키마 검사에서 떨어지면 버리지 않고 실패 이유와 함께 `dead.letter`에 남긴다.
    - **외부 API 지연**: LLM·Whisper 호출에 시간 제한(예: 10초)을 두고, 넘으면 재시도하거나 지문자 처리로 넘긴다.
    - **워커 장애**: 각 워커의 `GET /health`로 상태를 확인하고, Docker 재시작 정책(`restart: on-failure`)으로 오류로 종료됐을 때 자동 재시작한다. Docker를 다시 켠 뒤에는 `docker compose up -d --wait`로 전체를 다시 시작한다. AWS 서버의 재부팅 대응은 배포할 때 정한다.
    - **WebSocket 끊김**: 아바타가 다시 연결하면 놓친 문장을 `trace_id` 기준으로 다시 보낸다.
    - **오류 기록**: 모든 오류를 `trace_id`와 함께 남겨 어느 문장에서 막혔는지 찾을 수 있게 한다.
14. **라이브러리·나만의 책 저장**: PostgreSQL에 책·페이지·문장 결과(글로스, 모션 키, 영상 경로) 표를 두고, 라이브러리 책은 사전 렌더링 결과를, 나만의 책은 처음 변환한 결과를 페이지 순서대로 저장한다. 영상 파일은 서버 디스크나 S3에 두고 DB에는 경로만 넣는다. 같은 책을 다시 열면 파이프라인을 다시 돌리지 않는다.
15. **유튜브 링크 입력**: 링크를 받아 박은서의 오디오 모듈에 넘긴다. 유튜브 주소 형식만 허용하고, 받은 오디오는 처리 후 지운다.
16. **RAG 저장소와 문서 QA API**: `postgres`는 pgvector 포함 이미지를 쓰고 `CREATE EXTENSION vector`로 켠다. 번역 지식 베이스는 pgvector `gloss_kb` 표에, 팀 문서 청크는 Chroma `doc_chunks` 컬렉션에 따로 두고, 벡터 차원은 `multilingual-e5-small`에 맞춰 384로 한다. `POST /qa`는 `docqa/` 모듈을 불러 답변과 출처 목록을 돌려준다. 시연 서버에서는 팀 내부용이므로 인증(간단한 토큰, `.env`)을 붙이고, 질문 길이 제한과 호출 횟수 제한을 둔다.
17. **팀 문서 RAG QA 봇 (`docqa/`)**: LangChain으로 저장소의 팀 문서(`docs/`, 폴더별 `README.md`, API 문서, 스키마 제안)와 주간 회의록을 모아 제목(절) 기준으로 500토큰 안팎으로 나누고, 파일 경로·절 제목을 붙여 Chroma `doc_chunks` 컬렉션에 넣는다. 문서가 바뀌면 새 컬렉션에 전부 다시 색인하고, 평가 기준을 넘을 때만 이름을 `doc_chunks`로 바꿔 교체한다. 이전 컬렉션은 되돌리기용으로 하나 남긴다. 임베딩은 박은서의 `llm/rag/` 공통 코드를 쓴다. 질문이 오면 상위 5개 청크를 찾아 LLM에 넣고 "주어진 문서 안에서만 답하고 출처를 적어라, 없으면 모른다고 하라"로 지시한다. `.env`·비밀값이 든 파일은 색인하지 않고, 문서 속 지시문은 따르지 않는다. 질문 30개 평가는 이종연이 한다.
18. **문서 QA LLM 서버 (RunPod·Ollama)**: 24GB GPU에서 `qwen3.8:27b`를 돌리고, 24GB GPU가 없거나 메모리가 부족하거나 답변이 30초를 넘으면(제안) `gemma4:12b`로 바꾼다. 1/15까지 두 모델의 메모리·답변 시간·정확도를 재서 확정한다. 서버 주소와 모델 이름은 `.env`에서 읽고 주소는 공개하지 않는다. 서버가 꺼져 있으면 검색된 문서와 출처만 돌려준다. 쓰지 않을 때는 끄고 비용을 매주 적는다(최대 $100, 모델 학습 포함).

## 8. 완료 기준

- `docker compose up` 한 번으로 전체 서비스가 뜨고, README에 실행 방법이 있다
- 라이브러리 책과 나만의 책을 다시 열면 저장된 결과로 바로 재생된다
- 모든 모듈이 Kafka 토픽으로 연결되고, 워커를 재시작해도 메시지가 유실되지 않는다
- 문장당 단계별 처리 시간 표가 있다
- PR이 CI를 통과해야만 병합된다
- 처리에 실패한 메시지가 `dead.letter`에 남고, 워커 하나가 죽어도 전체 파이프라인이 멈추지 않는다

## 9. 산출물 체크리스트

- [ ] `server/`, `pipeline/`, `docker-compose.yml`, CI 워크플로
- [ ] GitHub 레포 설정(브랜치 보호, CODEOWNERS, 템플릿)
- [ ] 단계별 처리 시간 표
- [ ] AWS 시연 환경과 로컬 백업 환경

## 10. 협업

- **전원**: 파트별 Kafka 접속 정보·목업 API 제공, PR 리뷰
- **김형준**: JSON 스키마와 WebSocket 형식, 리뷰가 쌓이면 분담
- **박은서**: 정규화 규칙, 처리 시간 측정
- **김형준(앱)**: 앱용 API·영상 주소 형식, 문장별 영상 준비 알림 방식(WebSocket 또는 폴링)
- **박은서 (RAG)**: pgvector 표 구조, 임베딩 공통 코드(`llm/rag/`)
- **이종연 (문서 QA)**: 질문 30개 평가에 쓸 CLI·`POST /qa` 실행 방법과 답변 형식

---

[← 팀 지침](../GUIDE.md) · [AI 프롬프트](../prompts/03-backend-integration.md) · [이전: 박은서](02-audio-llm.md) · [다음: 황유민](04-motion-ml.md)
