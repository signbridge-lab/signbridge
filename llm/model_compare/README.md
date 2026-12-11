# LLM 모델 비교 (12/11~12/14 PoC)

- 담당: 박은서
- 목적: 지침서 3.5 "LLM 모델 2개를 10문장으로 비교해 결정". 같은 10문장(동화 5 + 동요 5)을 모델별로 ASL 글로스로 바꿔, 스키마 통과율·어휘 밖 단어·비용·응답 시간을 비교한다.
- 출력 형식: `shared/schemas/topics/sign.gloss.schema.json`의 `signs`·`sentence_type`과 같다.

## 파일

| 파일 | 내용 |
| --- | --- |
| `sentences.json` | 비교용 10문장. 정답 100문장(평가용)과 겹치지 않게 한다 |
| `vocab_draft.json` | **임시** 어휘 목록. 정식 어휘 100개(황유민과 12/14까지)가 나오면 교체 |
| `compare.py` | 비교 스크립트. 결과는 `results/`에 CSV로 저장(커밋 안 함) |
| `tests/test_check_output.py` | 출력 스키마를 어긴 답(type 빠짐·값 오류·남는 필드 등)이 통과하지 않는지 확인 |

## 실행

저장소 루트에서:

```bash
python -m venv .venv
.venv/Scripts/pip install -r llm/requirements.txt     # macOS·Linux: .venv/bin/pip

# API 호출 없이 동작만 확인
.venv/Scripts/python -m llm.model_compare.compare --mock

# 실제 비교 (요금이 나간다). 먼저 --limit 1로 1문장만 시험
.venv/Scripts/python -m llm.model_compare.compare --models claude-opus-5-5 claude-sonnet-5-5 --limit 1
```

- 인증: 저장소 루트 `.env`의 `LLM_API_KEY`(Claude Console에서 만든 `sk-ant-api...` 키)를 읽는다. 비어 있으면 `ant auth login`으로 로그인한 Console 계정을 쓴다. 코드·결과 파일에 키를 쓰지 않는다.
- 같은 모델·effort·문장 조합은 `.cache/`에 저장해 다시 실행해도 요금이 나가지 않는다.
- `--effort`(기본 `medium`)로 사고 깊이를 바꿀 수 있다.

## 결과 (2026-12-10, effort `medium`, 임시 어휘 61개)

| 항목 | Claude Opus 5.5 | Claude Sonnet 5.5 |
| --- | --- | --- |
| 스키마 통과 | 10/10 | 10/10 |
| 어휘 밖 `word` 글로스 | 0 | 0 |
| 10문장 비용 | $0.080 | $0.030 |
| 평균 응답 시간 | 2.7초 | 1.6초 |
| 원문에 없는 단어 추가 | 없음 | 1건 (story-02에 `YESTERDAY` 추가) |
| 뜻이 빠진 문장 | 없음 | 2건 (song-03 노 젓기 → `GO`, song-05 `WATER SPOUT` 빠짐) |

**"스키마 통과"의 뜻**: 모델 출력의 `signs`와 `sentence_type` 두 필드를 출력 스키마(`compare.py`의 `GlossOutput`, pydantic)로 검사해 모두 통과한 문장 수다. 규칙은 `shared/schemas/topics/sign.gloss.schema.json`의 payload와 같다.
- `signs`: 1개 이상, 각 항목은 `gloss`(`^[A-Z][A-Z0-9-]*$`)와 `type`(`word` 또는 `fingerspell`)이 꼭 있고 다른 필드는 없음
- `sentence_type`: `statement`, `yn_question`, `wh_question`, `negation` 중 하나
- 이 두 필드 밖의 필드가 있으면 실패
- `start_ms`·`end_ms`는 입력 모듈이 붙이는 값이라 이 검사에 들어가지 않는다
- 어휘 밖 단어는 스키마와 따로 센다 (위 "어휘 밖 `word` 글로스" 줄)

처음(12/10) 검사 코드는 `type`을 확인하지 않았다. 12/11 위 검사로 바꾸고 캐시에 저장된 같은 출력으로 다시 돌려(추가 요금 없음) 두 모델 모두 10/10을 다시 확인했다. 검사 테스트: `python -m pytest llm/model_compare/tests`

문장별 글로스 (fs = 지문자)

| id | 원문 | Opus 5.5 | Sonnet 5.5 |
| --- | --- | --- | --- |
| story-01 | The little girl walks to the big house. | LITTLE GIRL WALK BIG HOUSE | LITTLE GIRL WALK BIG HOUSE |
| story-02 | The wolf was very hungry and angry. | WOLF VERY HUNGRY ANGRY | YESTERDAY WOLF VERY HUNGRY ANGRY |
| story-03 | Where is my mother? | MY MOTHER WHERE | MY MOTHER WHERE |
| story-04 | The boy did not want to eat the bread. | BOY NOT WANT EAT BREAD | BOY WANT EAT BREAD NOT |
| story-05 | Yesterday the happy bird sang in the tree. | YESTERDAY HAPPY BIRD SING IN TREE | YESTERDAY BIRD HAPPY SING IN TREE |
| song-01 | Twinkle, twinkle, little star, how I wonder what you are. | LITTLE STAR I WONDER YOU WHAT | LITTLE STAR I WONDER YOU WHAT |
| song-02 | Mary had a little lamb, its fleece was white as snow. | MARY(fs) HAVE LITTLE LAMB LAMB VERY WHITE | MARY(fs) HAVE LITTLE LAMB LAMB WHITE SNOW |
| song-03 | Row, row, row your boat, gently down the stream. | ROW(fs) YOUR BOAT GENTLE DOWN STREAM | YOUR BOAT GO DOWN STREAM GENTLE |
| song-04 | Are you sleeping, Brother John? | BROTHER JOHN(fs) YOU SLEEP | YOU SLEEP BROTHER JOHN(fs) |
| song-05 | The itsy bitsy spider went up the water spout. | LITTLE SPIDER CLIMB UP WATER SPOUT(fs) | SPIDER CLIMB UP |

해석과 한계

- 동화 문장은 두 모델이 거의 같다. 차이는 노래 가사 풀어쓰기에서 났고, Opus가 원문 뜻을 더 많이 남겼다.
- 부정(`NOT` 위치)과 형용사 순서 차이는 둘 다 ASL에서 쓰는 어순이라 틀렸다고 보지 않았다.
- 10문장·정답 글로스 없이 눈으로 본 1차 비교다. 정확도는 정답 100문장이 나온 뒤 다시 잰다.
- 비용은 문장 1000개 기준 Opus 약 $8, Sonnet 약 $3로 둘 다 예산($100) 안이다(RAG로 프롬프트가 길어지면 더 늘어난다).

**제안 (TEAM DECISION NEEDED, PM 확인 필요)**: 번역 품질이 중요하고 지연 목표(60초)에 비해 응답 시간 차이가 작으므로 **Claude Opus 5.5**를 기본으로 쓰고, 비용이 문제가 되면 Sonnet 5.5로 바꿔 다시 비교한다.
