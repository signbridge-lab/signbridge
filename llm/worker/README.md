# llm/worker/ — 글로스 워커

영어 문장(`text.clean`)을 받아 글로스(`sign.gloss`)를 돌려준다. 이슈 #98에서 정한 `POST /gloss`, 포트 8004.

글로스를 만드는 방법은 환경 변수 `GLOSS_TRANSLATOR`로 고른다. 실수로 비용이 나가지 않게 기본은 `fake`다.

| 값 | 하는 일 | 키와 비용 |
|---|---|---|
| `fake` (기본) | 어떤 문장에도 같은 답(SHINE SMALL STAR). 서버 연결 시험용이고 번역이 아니다 | 필요 없음 |
| `claude` | Claude Opus 5.5가 번역. 지시문은 `llm/prompt_poc`의 `C_order` | 저장소 루트 `.env`의 `LLM_API_KEY`, 문장마다 비용 |

## 실행 (레포 루트에서)

```bash
pip install -r llm/requirements.txt
python -m uvicorn llm.worker.app:app --port 8004
```

Claude로 번역할 때는 켜기 전에 값을 정한다. PowerShell은 `$env:GLOSS_TRANSLATOR="claude"`, bash는 `export GLOSS_TRANSLATOR=claude`.

서버 쪽에는 `GLOSS_WORKER_URL=http://127.0.0.1:8004`를 넣는다.

## 요청과 응답

| 주소 | 요청 | 응답 |
|---|---|---|
| `POST /gloss` | `text.clean` ([예시](../../shared/schemas/examples/valid/text.clean.text.json)) | 200, `sign.gloss` ([예시](../../shared/schemas/examples/valid/sign.gloss.json)) |
| `GET /health` | | `{"status": "ok", "translator": "fake"}` (또는 `"claude"`) |

`trace_id`, `start_ms`, `end_ms`는 받은 값을 그대로 돌려준다.

실패하면 본문은 `dead.letter` 모양이고 이유는 `payload.reason`에 있다(모션 워커와 같은 방식).

| 코드 | 언제 |
|---|---|
| 422 | 받은 메시지가 잘못됨(빈 문장, 빠진 필드, 시작이 끝보다 늦음), 아직 처리하지 않는 카메라 이미지 |
| 503 | 다시 시도해도 글로스를 만들지 못함 |

## 다시 시도

처음 한 번 뒤에 최대 3번 더 해 본다. 규칙에 맞는 답이 나오면 바로 멈추고, 끝내 안 되면 틀린 답을 내보내지 않고 503으로 이유를 돌려준다.

| 상황 | 하는 일 |
|---|---|
| 답의 모양이 다름, 어휘 100개에 없는 단어 | 틀린 답과 이유를 Claude에게 알려 주고 바로 다시 |
| 연결 끊김, 20초 안에 답이 없음, Claude가 바쁨(429, 500번대) | 1초, 2초, 3초 쉬고 다시 |
| 키 오류, 거절, 답이 너무 길어 끊김 | 다시 하지 않음 (다시 해도 같은 결과일 가능성이 크고 비용만 듦) |

서버가 60초까지 기다리므로 모두 합쳐 50초 안에 끝낸다. 시간이 모자라면 3번을 다 하지 않는다. 실제로 다시 한 횟수는 `payload.retry_count`에 있다.

이 검사는 모양과 단어만 본다. 뜻이 맞는지는 평가 100문장으로 따로 잰다.

## 파일

- `service.py`: 받은 메시지와 결과를 검사하고 다시 시도하며 `sign.gloss`를 만드는 함수, 가짜 답 `fake_translate`
- `claude.py`: Claude 호출
- `app.py`: 위 함수를 HTTP로 감싼 것

## 아직 없는 것

유의어와 지문자 처리, 번역 RAG, `metrics` 기록.
