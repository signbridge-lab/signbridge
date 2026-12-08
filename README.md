# signbridge — 수어 번역 E2E 시스템

뉴스·노래 음성, 자막 파일, 카메라로 찍은 글자를 받아 LLM이 ASL 글로스로 번역하고, 3D 아바타가 수어로 보여주는 시스템이다. 5명이 8주 동안 만든다(기준일 2026-12-07).

- 방송 수어 통역처럼 일정 시간 늦게 시작하되 시작 후에는 끊기지 않는 **지연 스트리밍** 방식이다. 목표는 입력 후 60초 안에 재생 시작, 이후 끊김 없이 이어서 재생이다.
- 아바타는 **표정**과 **자유로운 손 움직임**(손가락 벌림·엄지 맞대기·손목 회전·손바닥 방향)을 가장 중요한 품질 기준으로 삼는다.

> 전체 기준 문서: [수어프로젝트 지침서](docs/수어프로젝트_지침서.md). README와 개인 지침은 이 문서를 옮긴 것이고, 내용이 다르면 지침서가 기준이다.

## 팀원과 개인 지침

이름을 누르면 각자 할 일(주차별 체크리스트, 구현 가이드, 완료 기준)을 정리한 지침으로 이동한다. 모두 아래 [공통 규칙](#공통-규칙)을 먼저 읽는다.

AI 도구를 쓸 때는 같은 맥락에서 시작하도록 [AI 프롬프트](docs/prompts/00-common.md)를 대화 첫머리에 붙여 넣는다. Claude Code는 루트의 [CLAUDE.md](CLAUDE.md)를, Codex는 [AGENTS.md](AGENTS.md)를 자동으로 읽는다.

| 이름 | 지침 | AI 프롬프트 |
| --- | --- | --- |
| 이종연 | [지침](docs/guides/01-edge-vision.md) | [프롬프트](docs/prompts/01-edge-vision.md) |
| 박은서 | [지침](docs/guides/02-audio-llm.md) | [프롬프트](docs/prompts/02-audio-llm.md) |
| 신경호 | [지침](docs/guides/03-backend-integration.md) | [프롬프트](docs/prompts/03-backend-integration.md) |
| 황유민 | [지침](docs/guides/04-motion-ml.md) | [프롬프트](docs/prompts/04-motion-ml.md) |
| 김형준 | [지침](docs/guides/05-avatar-pm.md) | [프롬프트](docs/prompts/05-avatar-pm.md) |
| 공통 | [README 공통 규칙](#공통-규칙) | [공통 프롬프트](docs/prompts/00-common.md) |

| 이름 | 파트 | H/W | 핵심 S/W | 주요 산출물 |
| --- | --- | --- | --- | --- |
| [이종연](docs/guides/01-edge-vision.md) | 엣지·비전 | Raspberry Pi, Pi 카메라 모듈, Pi 모니터 | Picamera2, OpenCV, YOLO, NCNN | 카메라 입력 모듈, 파인튜닝된 YOLO 모델 |
| [박은서](docs/guides/02-audio-llm.md) | 오디오·LLM | 개인 노트북, 테스트용 마이크·스피커 | Whisper API, Demucs, LLM API | 음성·자막 입력 모듈, LLM 워커, 평가 데이터 100문장, 자동 채점 스크립트 |
| [신경호](docs/guides/03-backend-integration.md) | 백엔드·통합 | 개인 노트북, AWS EC2 | FastAPI, Kafka, PostgreSQL, Redis, Docker | 서버, Kafka 파이프라인, 배포 환경, CI |
| [황유민](docs/guides/04-motion-ml.md) | 모션 데이터·ML | 개인 노트북, (필요 시) RunPod GPU | MediaPipe, PySpark, PyTorch | 모션 DB, 모션 워커, 수어 인식 모델 |
| [김형준](docs/guides/05-avatar-pm.md) | 3D 아바타·PM·기술 리드 | MacBook Pro M6 | Blender, VRM, Python(bpy) | 아바타 재생·렌더링, JSON 스키마, 일정·평가 관리 |

## 목차

- [프로젝트 한눈에 보기](#프로젝트-한눈에-보기)
- [전체 아키텍처](#전체-아키텍처)
- [문장 하나가 처리되는 과정](#문장-하나가-처리되는-과정)
- [웹 화면 디자인 (시안)](#웹-화면-디자인-시안)
- [공통 규칙](#공통-규칙)
- [인프라와 예산](#인프라와-예산)
- [라즈베리파이 배선 (엣지 셋업)](#라즈베리파이-배선-엣지-셋업)
- [주차별 마일스톤](#주차별-마일스톤)
- [개발 범위: 필수와 선택](#개발-범위-필수와-선택)
- [리스크와 대응](#리스크와-대응)
- [용어 정리](#용어-정리)

## 프로젝트 한눈에 보기

| 구분 | 내용 |
| --- | --- |
| 입력 | 뉴스·노래 음성(오디오 파일, 실시간은 10~20초 단위 분할 전송), 자막(SRT/VTT), 라즈베리파이 카메라 이미지 |
| 처리 | 텍스트 통합 → LLM 글로스 변환 → 모션 DB 조회 → 동작 보간 |
| 출력 | 3D 아바타 수어 영상 (Blender 렌더링) |
| 언어 | 영어 → ASL 우선, 이후 KSL 확장 가능 구조 |
| 핵심 기술 | YOLO, Whisper, LLM API, Kafka, Spark, PyTorch, MediaPipe, Blender |
| 지연 목표 | 입력 후 60초 안에 재생 시작, 이후 끊김 없이 이어서 재생 (7주차 측정 후 단축) |
| 검증 | 성능 지표, 수어 인식 모델 자동 채점, 손 모양·표정 정량 비교, ASL 사용자 평가 |
| 제외 | 프론트엔드(웹 뷰어). 추후 React + Three.js + three-vrm 웹으로 추가 예정 |

## 전체 아키텍처

![signbridge 전체 아키텍처](docs/images/architecture.png)

<details>
<summary>같은 구조의 텍스트 버전(Mermaid)</summary>

```mermaid
flowchart TB
    subgraph IN[입력]
        CAM["카메라 (이종연)<br/>Raspberry Pi + YOLO"]
        AUD["음성 (박은서)<br/>Whisper · Demucs"]
        SUB["자막 (박은서)<br/>SRT/VTT 파서"]
    end
    BUS["서버 + Kafka 이벤트 버스 (신경호)<br/>input.raw → text.clean → sign.gloss → sign.motion · metrics"]
    LLM["LLM 워커 (박은서)<br/>문장 → ASL 글로스"]
    MOT["모션 워커 (황유민)<br/>글로스 → 키포인트 조회"]
    MET["지표 수집 (신경호)<br/>처리 시간 · 미등록 단어"]
    AVA["3D 아바타 (김형준)<br/>리타기팅 · 보간 · 표정 · 렌더링"]
    subgraph OFF[오프라인: 데이터 처리 · 모델 학습]
        SPK["Spark 배치 (황유민)<br/>WLASL 키포인트 → 모션 DB · 학습 데이터"]
        ML["학습 모델 (황유민 · 이종연)<br/>수어 단어 인식 · YOLO 파인튜닝"]
    end
    CAM --> BUS
    AUD --> BUS
    SUB --> BUS
    BUS <--> LLM
    BUS <--> MOT
    BUS --> MET
    BUS -- "sign.motion · WebSocket" --> AVA
    SPK --> ML
    AVA -. "자동 채점 (박은서)" .-> ML
```

</details>

> 그림 원본: [docs/design/architecture.html](docs/design/architecture.html). 고친 뒤 브라우저로 열어 캡처해 `docs/images/architecture.png`를 바꾼다.

문장 하나는 입력 → `input.raw` → 서버 정규화 → `text.clean` → LLM 워커 → `sign.gloss` → 모션 워커 → `sign.motion` → 아바타 순서로 흐른다. 오프라인 영역은 실시간 경로가 쓸 모션 DB와 모델을 미리 만들고, 아바타 품질을 자동으로 채점한다.

## 문장 하나가 처리되는 과정

예시 문장: 뉴스 음성 "It will rain in Seoul tomorrow."

1. **박은서(오디오)**: Whisper가 문장과 단어 타임스탬프를 만들고 `input.raw`에 발행한다.
2. **신경호(서버)**: 문장을 정규화해 `text.clean`에 발행한다. `trace_id`는 1단계 입력 모듈이 만든 것을 그대로 유지한다.
3. **박은서(LLM 워커)**: 어휘 목록 안에서 `TOMORROW RAIN SEOUL(지문자)`로 바꾸고 `sign.gloss`에 발행한다.
4. **황유민(모션 워커)**: 모션 DB에서 단어별 키포인트를 찾아 이어 붙이고 `sign.motion`에 발행한다.
5. **신경호(WebSocket)**: 모션을 아바타 클라이언트로 전달한다.
6. **김형준(아바타)**: VRM 뼈대에 리타기팅하고 필터·블렌딩·표정을 넣어 영상으로 렌더링한다.
7. **평가**: 모든 단계가 `metrics`에 시각을 남겨 처리 시간을 재고, 아바타 키포인트는 수어 인식 모델로 자동 채점한다.

카메라 입력은 1단계만 다르다. 이종연의 파이가 글자 영역 이미지를 보내고, LLM 워커가 이미지에서 글자를 읽는다.

## 웹 화면 디자인 (시안)

프론트엔드는 이번 범위에서 빠져 있지만, 나중에 만들 웹 뷰어의 모습을 미리 정해 둔 시안이다. 메뉴는 **동화 · 동요 · 나만의 책** 셋이다. 서가에서 동화를 고르면 펼친 책과 아바타 무대가 마주 보고, 책장을 넘기며 수어로 읽어 준다. 서가에 없는 책은 라즈베리파이 카메라로 한 쪽씩 찍어 나만의 책으로 만들고, 동요는 유튜브 링크를 넣으면 영상 자막이 아니라 노래 소리에서 가사를 들어 수어로 바꾼다.

![동화 읽기 화면](docs/images/design/02-story-reader.png)

| 서가 (첫 화면) | 나만의 책: 카메라로 찍기 |
| --- | --- |
| ![서가](docs/images/design/01-library.png) | ![책 찍기](docs/images/design/03-scan-book.png) |
| **나만의 책: 글자를 못 읽은 쪽** | **나만의 책: 수어 만드는 중** |
| ![찍기 오류](docs/images/design/04-scan-error.png) | ![만드는 중](docs/images/design/05-my-book-preparing.png) |
| **동요: 노래 소리에서 가사 듣는 중** | **동요: 원본과 나란히 수어 재생** |
| ![동요 듣는 중](docs/images/design/06-song-listening.png) | ![동요 재생](docs/images/design/07-song-playing.png) |

![모바일 (서가 · 동화 읽기 · 동요)](docs/images/design/08-mobile.png)

- 서가의 동화는 미리 만들어 두어 누르면 바로 재생한다. 찍은 책과 동요만 "시작까지 N초"를 보여 주는 지연 스트리밍이다.
- 지금 읽는 문장은 책에서는 형광펜, 아바타 무대에서는 글로스 칩으로 함께 표시한다.
- 아바타가 주인공이라 무대만 어둡게 하고 나머지는 밝게 둔다. 빨간 강조색은 지금 읽는 부분, 진행 중인 단계, 오류에만 쓴다.
- 표지 그림은 평면 도형으로 그린 임시 그림이고, 실제 그림책 삽화나 캐릭터는 쓰지 않는다. 아바타 그림도 자리만 잡은 임시 그림이다.
- 글꼴은 IBM Plex Sans KR(화면), IBM Plex Serif(책 본문), IBM Plex Mono(글로스·시간).
- 원본: [docs/design/web-viewer.html](docs/design/web-viewer.html) (브라우저로 열면 모든 화면과 색·글자 기준이 나온다)

## 공통 규칙

모든 모듈은 같은 메시지 형식과 토픽 이름을 쓰고, 형식은 `shared/schemas`에서 김형준이 관리한다.

### 공통 메시지 형식 (모든 Kafka 메시지)

```json
{
  "msg_id": "uuid",
  "source": "camera | audio | subtitle | server | llm | motion",
  "created_at": "2026-12-10T09:00:00Z",
  "trace_id": "입력 모듈이 처음 만들고 끝까지 유지하는 문장 단위 id",
  "payload": { }
}
```

### Kafka 토픽

| 토픽 | 쓰는 사람 | 읽는 사람 |
| --- | --- | --- |
| `input.raw` | 이종연(카메라), 박은서(음성·자막) | 신경호(서버) |
| `text.clean` | 신경호 | 박은서(LLM 워커) |
| `sign.gloss` | 박은서 | 황유민(모션 워커) |
| `sign.motion` | 황유민 | 신경호(WebSocket) → 김형준(아바타) |
| `metrics` | 모든 모듈 | 신경호(처리 시간 측정) |
| `dead.letter` | 모든 모듈 | 신경호(실패 메시지 확인·재처리) |

### GitHub

- 레포 하나(모노레포, `signbridge-lab/signbridge`)에 파트별 폴더
- 브랜치: `main`(시연용, 보호) ← `develop`(통합) ← `feat/<파트>-<기능>`, `fix/<내용>`
- PR 승인: 김형준 또는 신경호 1명 + CI 통과. 기본 리뷰어는 신경호. `shared/schemas` 변경은 김형준 필수 승인(CODEOWNERS)
- 하나의 이슈에 하나의 작은 PR, 본문에 `Closes #번호`
- 커밋 메시지: Conventional Commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`)
- 칸반: Backlog → Todo → In progress → Review → Done, 마일스톤 = 주차
- 태그: 4주차 통합 `v0.4`, 7주차 코드 확정 `v1.0`

```
signbridge/   (github.com/signbridge-lab/signbridge)
├─ edge/        # 이종연: 라즈베리파이, YOLO
├─ audio/       # 박은서: Whisper, Demucs, 자막
├─ llm/         # 박은서: 프롬프트, 글로스 변환
├─ server/      # 신경호: FastAPI, DB, WebSocket
├─ pipeline/    # 신경호: Kafka 토픽·워커
├─ spark/       # 황유민: 배치 전처리, 스트리밍 지표
├─ motion/      # 황유민: 키포인트, 단어 사전
├─ ml/          # 황유민·이종연: 수어 인식, YOLO 학습
├─ avatar/      # 김형준: Blender 스크립트, 리타기팅
├─ shared/schemas/  # 모듈 간 JSON 스키마
├─ docs/        # 기획서, UR/SR, 회의록
└─ docker-compose.yml
```

### 보안

- API 키·AWS 자격 증명은 `.env`(`.gitignore` 등록)와 GitHub Secrets에만 둔다. `.env.example`만 공유한다
- 라즈베리파이와 레포에는 API 키를 절대 두지 않는다
- Secret scanning, push protection, Dependabot을 켠다
- 데이터셋 원본 영상은 레포에 올리지 않는다(용량·라이선스). 다운로드 스크립트만 올린다

## 인프라와 예산

| 자원 | 용도 | 비용 관리 |
| --- | --- | --- |
| LLM·Whisper API | 글로스 변환, 음성 인식 | 총 $100. 사용 한도 설정, 개발 중 캐시·목업 응답 |
| AWS (EC2 등) | 서버, Kafka, DB 배포와 시연 | AWS Budgets 알림, 안 쓸 때 인스턴스 중지 |
| RunPod | 로컬에서 느린 모델 학습 | 학습할 때만 실행, 끝나면 즉시 중지 |
| MacBook Pro M6 | 3D 작업, 기본 학습(MPS), 로컬 개발 | - |
| Raspberry Pi | 카메라 입력, Kafka Producer | - |

비용은 PM(김형준)이 매주 점검한다.

## 라즈베리파이 배선 (엣지 셋업)

카메라 글자 입력(이종연 파트)용 Raspberry Pi 3B, 7인치 디스플레이, 카메라 모듈을 연결하는 방법이다. 모니터 정확한 모델은 아직 확인 안 됨 → **1세대 공식 7인치 터치 디스플레이 기준으로 가정**했다. 다른 모니터면 ②③은 그 제품 설명서를 따른다.

![Raspberry Pi 3B 배선도](docs/images/rpi3b-wiring.svg)

| 순서 | 부품 | Pi 3B 쪽 위치 | 방향·주의 |
| --- | --- | --- | --- |
| ① | 카메라 모듈 (CSI 리본) | `CAMERA` 커넥터 (HDMI와 오디오 잭 사이) | 고정 탭을 올리고 리본의 **은색 접점이 HDMI 쪽**, 파란 면이 이더넷 쪽을 보게 꽂은 뒤 탭을 눌러 고정 |
| ② | 디스플레이 리본 (DSI, 15핀) | `DISPLAY` 커넥터 (보드 왼쪽, microSD 쪽) | Pi 쪽은 **접점이 USB·이더넷 쪽**. 디스플레이 어댑터 쪽은 접점이 위(디스플레이 반대쪽) |
| ③ | 디스플레이 전원 점퍼 2개 | GPIO 헤더 | 빨강: 디스플레이 `5V` → **GPIO 4번(5V)**, 검정: 디스플레이 `GND` → **GPIO 6번(GND)**. 막혀 있으면 2번 / 다른 GND 핀. SCL·SDA는 Pi 3B에선 연결 안 함 |
| ④ | 전원 | microUSB | **5V 2.5A** 어댑터(공식 어댑터 권장). 모든 선을 꽂은 뒤 맨 마지막에 연결 |

- 리본은 반드시 전원을 뺀 상태에서 꽂고 뺀다.
- 디스플레이를 따로 microUSB 전원으로 켜도 된다. 그때는 ③ 점퍼를 Pi에 연결하지 않는다.
- Pi 3B 이후 모델은 디스플레이를 자동 인식하므로 `config.txt` 수정이 필요 없다.
- 출처: [Raspberry Pi 공식 문서 · Touch Display](https://www.raspberrypi.com/documentation/accessories/display.html), [The MagPi · 카메라 시작하기](https://magazine.raspberrypi.com/articles/get-started-pi-camera). 그림의 부품 위치는 개략도라 실제 비율과 조금 다를 수 있다.

## 주차별 마일스톤

| 주차 | 마일스톤 | 완료 확인 |
| --- | --- | --- |
| 1주차 | 기획 확정, UR·SR, JSON 스키마 초안, 어휘 100개 | 문서 3종 `docs/`에 업로드 |
| 2주차 | 기술 조사 + 파트별 PoC, 3D/2D 결정 | 파트별 PoC 데모 |
| 3주차 | 목업 데이터로 모듈별 1차 개발 | 모듈별 단독 실행 |
| 4주차 | 1차 통합: 자막 → LLM → 서버 → 아바타 (직접 호출) | `v0.4` 태그 |
| 5주차 | Kafka 전환, 음성·카메라 입력 연결, 모델 학습 | 입력 3종 동작 |
| 6주차 | 필수 기능 완성, 자동 채점, 필수 항목 점검 | 점검표 통과 |
| 7주차 | 안정화, 성능 측정, 사용자 평가, 코드 확정 | `v1.0` 태그 |
| 8주차 | 시연 리허설, 발표 자료 | 시연 영상 |

## 개발 범위: 필수와 선택

필수 항목을 6주차 말까지 모두 끝내고, 점검을 통과한 경우에만 7주차에 선택 항목을 우선순위 순서대로 진행한다.

### 필수

| 항목 | 담당 | 완료 기준 |
| --- | --- | --- |
| 핵심 파이프라인 (입력 3종 → LLM → 모션 → 아바타) | 전체 | 뉴스 문장이 아바타 수어로 끝까지 출력, 입력 후 60초 안에 재생 시작·끊김 없음 |
| Kafka 이벤트 버스 | 신경호 | 모든 모듈이 토픽으로 연결, 워커 재시작 후 메시지 재처리 시연 |
| Spark 배치 전처리 | 황유민 | 어휘 100개 키포인트 추출, 단일 프로세스 대비 처리 시간 비교 |
| 수어 단어 인식 모델 + 아바타 자동 채점 | 황유민·박은서 | Top-1 정확도와 아바타 동작 인식률 수치 |
| YOLO 파인튜닝 | 이종연 | 기본 모델 대비 mAP 비교 |
| 아바타 표정·손 (원본 표정 재현, 손가락 3D 회전, 떨림 필터, 블렌딩) | 김형준 | 원본 대비 손가락 각도·표정 수치 차이 표, 단어 전환 시 튀는 동작 없음 |
| 성능 평가 | 박은서·신경호 | 글로스 변환 정확도, 단계별 처리 시간 표(렌더링 시간 별도), 재생 시작 지연 |
| 사용자 평가 | 김형준(섭외)·전체 | ASL 사용자 3~5명(온라인 가능)의 이해도, 손 모양·표정 점수 |

### 선택 (우선순위 순)

1. 노래 데모 (박은서): 보컬 분리, 가사 풀어쓰기, 박자 동기화
2. Spark 스트리밍 지표 (황유민)
3. 프롬프트 인젝션 방어와 공격 테스트 (신경호)

후속 과제(8주 범위 밖): 소형 LLM 파인튜닝 비교 실험, 양방향 번역(카메라 앞 수어를 텍스트로), 방향 동사

### 운영 규칙

- 6주차 말 PM이 필수 항목을 점검한다. 미완료 항목이 있으면 선택 항목은 시작하지 않는다
- 선택 항목은 자기 필수 항목을 끝낸 사람부터 맡는다
- 7주차 코드 확정 때 끝나지 않은 선택 항목은 발표에서 '후속 과제'로 다룬다

## 리스크와 대응

| 리스크 | 대응 |
| --- | --- |
| Pi 3B 추론 속도 부족 | 2주차 측정 후 초당 1장 미만이면 파이는 화면이 바뀔 때만 사진을 보내고 검출은 서버에서 수행. 엣지 추론 시연이 꼭 필요하면 Pi 4(약 10만 원) 구매 |
| 리타기팅 난이도로 3D 일정 지연 | 2주차 PoC 후 주말에 결정. 실패 시 2D 키포인트 스켈레톤으로 대체 |
| 5명 체제로 업무 집중 | 노래 데모는 선택, 리뷰가 쌓이면 김형준이 분담, 황유민 업무는 이종연·박은서가 주차별 지원 |
| LLM이 DB에 없는 단어 출력 | 어휘 JSON enum 제한 → 임베딩 유사도 대체 → 지문자 |
| Kafka·Spark로 복잡도 증가 | 4주차 통합은 직접 호출, 5주차 Kafka 전환, Docker Compose로 한 번에 실행 |
| 인식 모델 학습 데이터 부족 | 어휘 100개 제한, 좌우 반전·속도 변형 증강 |
| YOLO 라벨링 시간 부족 | 300장부터 시작, 부족하면 공개 텍스트 검출 데이터셋 보충 |
| API 지연 누적 | 문장 단위 스트리밍, Redis 캐싱, LLM 워커 병렬화 |
| 비용 초과 | API 한도, 검출 시에만 전송, AWS·RunPod 미사용 시 중지 |
| 데이터셋 라이선스·확보 | 1주차 이용 조건 확인, 원본 영상 미공개. WLASL은 연구용이고 유튜브 링크가 많이 끊겨 있으므로, 확보가 부족하면 ASL Citizen으로 대체·보충 |
| 자동 채점 점수 부풀림 | 모션 DB에 쓴 영상은 인식 모델의 학습·테스트에서 모두 제외 |
| 사용자 평가 섭외 실패 | 국내 농인은 대부분 KSL을 쓰므로 1주차부터 해외 ASL 사용자 커뮤니티에 온라인 영상 평가를 요청, 안 되면 ASL 학습자로 대체 |
| 렌더링 지연 | 지연 스트리밍으로 재생 시작까지 60초 여유. 앞 문장 재생 중 다음 문장을 렌더링하고, 시연에는 Blender 화면 직접 재생(미리보기)도 준비 |

## 용어 정리

| 용어 | 뜻 |
| --- | --- |
| 글로스(gloss) | 수어 단어를 대문자 영어 단어로 적은 표기. 예: TOMORROW |
| 지문자(fingerspelling) | 알파벳 하나하나를 손으로 표현하는 방식. 사전에 없는 이름·지명에 사용 |
| 키포인트 | 영상에서 추출한 손·몸·얼굴 관절의 좌표 |
| 리타기팅 | 키포인트 움직임을 3D 아바타 뼈대에 옮기는 작업 |
| 토픽 / 컨슈머 그룹 | Kafka의 메시지 채널 / 같은 토픽을 나눠 읽는 워커 묶음 |
| VRM | 3D 휴머노이드 아바타 파일 형식 |
| mAP | 객체 검출 정확도 지표 |
| Top-1 / Top-5 | 모델의 1순위 / 5순위 안 예측에 정답이 있는 비율 |

## 라이선스

[MIT](LICENSE)
