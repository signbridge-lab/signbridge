# avatar/ — 3D 아바타

- 담당: 김형준
- 하는 일: 모션 워커의 결과(`sign.motion`과 키포인트)를 메인 아바타의 동작·표정으로 바꿔 수어 영상(MP4)으로 만든다.
- 지침: [docs/guides/05-avatar-pm.md](../docs/guides/05-avatar-pm.md)
- 규칙: 라이선스를 확인하지 않은 아바타·에셋은 올리지 않는다. 3D 모델의 면은 전부 사각형이어야 한다.
- **키포인트와 거기서 만든 영상은 레포·공개 링크에 올리지 않는다.** ASL Citizen·WLASL에서 나온 값이다.

> 1차 프로토타입 초안이다. HTTP 형식(#98)과 닿는 단어 목록은 **팀 합의 전 제안**이고, 영상은 ASL 사용자 검수 전이다.

## 준비와 실행

파이썬 3.12 이상과 ffmpeg가 필요하다. 모든 명령은 레포 루트에서 실행한다.

```bash
brew install ffmpeg                       # 우분투: sudo apt install ffmpeg libegl1 libgl1-mesa-dri
pip install -r avatar/requirements.txt
python -m uvicorn avatar.renderer.app:app --port 8002
```

서버 없이 파일로 바로 만들 수도 있다. 동화 쪽별 영상을 미리 만들 때 쓴다.

```bash
python -m avatar.renderer --motion sign.motion.json --keypoints keypoints.json --out 1.mp4
```

`keypoints.json`은 Redis `motion:<trace_id>`에 들어 있는 JSON 그대로다([motion/README.md](../motion/README.md)).
좌표는 `coords`로 구분하고 두 가지를 받는다. 다른 이름이거나 `version`이 맞지 않으면 422로 답한다.

| `coords` | `version` | 내용 |
| --- | --- | --- |
| `mediapipe-raw` | 0 | 지금 모션 워커가 보내는 값 |
| `shoulder-v1` | 1 | 양 어깨의 가운데가 0, 어깨 너비가 1 (황유민 제안 0004, #194. 확정 전) |

| 환경 변수 | 뜻 |
| --- | --- |
| `AVATAR_OUTPUT_DIR` | 영상을 두는 폴더. 기본 `avatar/out`(git이 무시함) |
| `AVATAR_UPLOAD_URL` | 완성된 MP4를 올릴 서버 주소. 예: `http://localhost:8000/sign-videos/{trace_id}`. 없으면 올리지 않는다 |
| `AVATAR_GL_BACKEND` | OpenGL 방식. 기본은 리눅스 `egl`, 맥·윈도우는 자동 |

## HTTP (제안, #98)

| 주소 | 내용 |
| --- | --- |
| `POST /render` | 본문 `{"motion": <sign.motion 메시지>, "keypoints": <Redis 문서>}`. 검사만 하고 202로 바로 답한다 |
| `GET /render/{trace_id}` | `status`: `queued` → `rendering` → `done` 또는 `failed` |
| `GET /render/{trace_id}/video` | 완성된 MP4 (업로드를 안 쓸 때) |
| `GET /health` | 살아 있는지 |

- 완성되면 `AVATAR_UPLOAD_URL`로 `PUT`한다. 본문은 MP4, 헤더는 `Content-Type: video/mp4`와 `X-Trace-Id`. 서버의 `PUT /sign-videos/{trace_id}`가 받는다([server/README.md](../server/README.md)).
- 형식이 틀리면 422, 같은 문장을 처리 중이면 409. 그리기나 업로드가 실패하면 3번 다시 해 보고 `failed`와 이유를 남긴다.
- 아바타는 메시지 봉투의 `source`에 없으므로 `metrics`·`dead.letter`는 서버가 이 결과를 보고 대신 남긴다. `error_type`과 `reason`은 `dead.letter`에 그대로 옮길 수 있다.
- 작업 목록은 메모리에만 있다. 렌더러를 다시 켜면 진행 중이던 문장은 다시 보내야 한다.

영상: 1080x860, 30fps, H.264, 소리 없음. 문장 앞뒤에 손을 올리고 내리는 14프레임(0.47초)이 붙어서
`sign.motion`의 n번 프레임은 영상의 n + 14번 프레임이다.

## 코드

| 파일 | 하는 일 |
| --- | --- |
| `renderer/keypoints.py` | 입력 검사, 배열로 바꾸기 |
| `renderer/retarget.py` | 사람 크기 맞추기 → 손 방향·손가락 각도 → 몸·두 손 닿기 → 단어 사이 잇기 → 팔꿈치 풀기와 관절 범위 |
| `renderer/fingerspelling.py` | 지문자 26글자의 표준 손 모양 |
| `renderer/contact_words.json` | 손이 몸이나 반대 손에 닿는 단어 (제안) |
| `renderer/expression.py` | 표정 수치 52개 → 인형 표정 14개, 의문·부정 표정과 고개 젓기 |
| `renderer/doll.py` | 인형 파일 읽기, 뼈 회전에 맞춰 겉면 움직이기 |
| `renderer/stage.py`, `look.py` | 그리기, 색과 조명 |
| `renderer/video.py` | ffmpeg로 MP4 쓰기 |
| `renderer/service.py`, `app.py` | 순서대로 처리, 다시 시도, 업로드, HTTP |

영상은 OpenGL(`moderngl`)로 그린다(2026-12-29 결정, 12/10의 Blender 렌더링 결정을 바꿈). 화면 없이 돌고 빠르다.
Blender는 모델을 만들고 고치는 데 쓴다.

## 지문자 (제안)

M·N·T·S·A는 모두 주먹이고 엄지 자리로만 구별되는데, 영상에서는 엄지가 손가락에 가려 키포인트의 엄지가 틀린다.
그래서 글로스가 `FS-M`처럼 `FS-`와 글자 하나인 구간은 손목 자리와 손 방향만 키포인트에서 가져오고, 손가락과 엄지는 `fingerspelling.py`의 표를 쓴다.

- 글자마다 구간 하나를 보낸다. `sign.motion` 스키마는 바꾸지 않는다. 글자만 적으면 낱말 `I`와 구별할 수 없어 `FS-`를 붙인다.
- 손은 화면에서 작아서, 지문자가 나오는 동안에는 카메라가 얼굴과 손만 담게 약 2배 다가간다.
- 두 손이 다 잡히면 더 높이 든 손만 쓰고 다른 손은 내린다.
- 같은 글자가 이어지면(PINOCCHIO의 CC) 두 번째 글자에서 손을 바깥으로 3.5cm 옮기고, 이름이 끝날 때까지 그 자리를 지킨다.
- 글자 하나는 15프레임, 글자 사이는 빈 구간 없이 보내면 된다.
- 구간 앞뒤 3프레임은 비우고 다음 글자로 손 모양을 바꾸는 데 쓴다.
- 손 방향은 바꾸지 않으므로 Q·P처럼 손끝이 아래를 보는 글자와 J·Z의 움직임은 키포인트를 따른다.

| 글자 | 엄지 |
| --- | --- |
| A | 주먹 옆 |
| S | 접은 손가락 앞 |
| T | 검지 밑, 끝이 검지와 중지 사이 |
| N | 검지·중지 밑, 끝이 중지와 약지 사이 |
| M | 검지·중지·약지 밑, 끝이 약지와 새끼 사이 |

## 인형 파일 (`assets/doll.npz`)

- 스컬타(Sculta 0.5.1)로 팀이 직접 만든 인형이다. 사각형 면 66,276개, 뼈 61개, 표정 14개.
- 데이터셋 값은 들어 있지 않다. 정점, 면, 뼈 자리와 가중치, 표정 모양, 몸 겉면까지의 거리표만 있다.
- 색은 정점이 아니라 `look.py`에 있다(수어 통역사 복장).

## 알려진 한계

- 손가락끼리, 두 손끼리 뚫는 것은 아직 막지 않는다. 손과 몸만 막는다.
- 사람이 할 수 없는 손목 각도를 키포인트가 요구하면 가장 가까운 각도로 바꾸므로 손바닥 방향이 달라진다(예: SHINE의 왼손, WHAT의 오른손).
- 지문자 동작은 모션 워커에 아직 없어 이름이 빠진다. 렌더러 쪽 준비는 아래 "지문자" 참고.
- 원본의 고개 움직임과 단어 입 모양은 옮기지 않는다.
- `mediapipe-raw` 문서에는 화면 비율이 없어 4:3과 16:9 가운데 추정한다. `shoulder-v1`은 추정하지 않는다.

## 테스트

```bash
pip install -r avatar/requirements-dev.txt
python -m pytest avatar/tests
```

손으로 만든 가짜 키포인트만 쓴다. OpenGL이 없는 PC에서는 그리는 테스트를 건너뛰고, CI에서는 CPU로 그린다.
