# sign.gloss 글로스 형식 제안 (어휘 100개 기준, TEAM DECISION NEEDED)

- 상태: 제안 (2026-12-14, 박은서). 지침서 12/11~12/14 "글로스 JSON 형식 제안". 스키마 확정(12/25)은 김형준이 한다.
- 범위: `topics/sign.gloss.schema.json` 초안을 **바꾸지 않았다**. 어휘 100개 후보(`llm/vocab/vocab_100.csv`, 피노키오·반짝반짝 작은별)로 실제 글로스를 만들어 보니 정해야 할 점을 모았다.
- 각 항목의 "추천"은 제안이고 확정이 아니다. 결정되면 스키마·예시·테스트를 함께 고친다.
- 예시 JSON은 `payload`만 적었다. 모두 지금 스키마의 `signs`·`sentence_type` 규칙과 어휘 100개를 통과하는지 확인했다(아래 "확인 방법").
- 0001과 겹치는 것(책·페이지 단위, metrics payload, 어휘 enum 위치)은 0001 번호를 적고 여기서는 글로스 쪽 내용만 쓴다.

## 지금 형식 (초안 그대로)

```json
{
  "signs": [
    {"gloss": "GEPPETTO", "type": "fingerspell"},
    {"gloss": "OLD", "type": "word"},
    {"gloss": "MAN", "type": "word"}
  ],
  "sentence_type": "statement",
  "start_ms": 0,
  "end_ms": 0
}
```
원문: "Geppetto is an old man." (관사·be동사는 뺀다, 이름은 지문자)

## 1. 어휘 제한을 어디서 거나 (0001의 7번)

`type: word`의 `gloss`는 어휘 100개 안의 단어여야 한다(지침서 3.7). 지금 스키마는 대문자 패턴만 본다.

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 스키마는 패턴만 두고, LLM 워커가 pydantic으로 어휘를 검사한 뒤 발행한다. 모션 워커도 받을 때 같은 목록으로 한 번 더 본다 | 어휘가 바뀌어도 스키마를 안 고침. 어휘 확정이 12/14 이후로 밀려도 영향 없음 | 스키마만 보고는 어휘 위반을 못 잡음 |
| B | 스키마 `gloss`에 100개 enum을 건다 (`word`일 때만) | 스키마 하나로 다 잡힘 | 단어 하나 바꿀 때마다 스키마 PR·김형준 승인. `if/then` 규칙이라 스키마가 복잡해짐 |

- 어느 안이든 **어휘 목록 파일 하나를 기준**으로 삼아야 한다. 지금은 `llm/vocab/vocab_100.csv`. 원고 머리말에는 `motion/vocab/`로 적혀 있어서, 확정본 위치를 정해야 한다 (박은서·황유민).
- 참고: `examples/valid/sign.gloss.json`의 `LAMB`는 어휘 100개에 없다. 어휘가 확정되면 예시 문장도 원고 문장으로 바꾸자고 제안한다.

## 2. 대명사·소유 표기

원고에 he(18번), his·they(각 7번), I·you(각 4번), my·your(각 2번)가 나온다. ASL 글로스는 가리키기를 `IX` 로 적는 관례가 있다.

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 영어 단어 그대로: `HE`, `I`, `YOU`, `THEY`, `MY`, `YOUR`, `HIS` | LLM이 실수하기 어렵고, 모션 데이터 이름(he, me, you, they, my, your)과 바로 맞음 | ASL 글로스 관례와 다름. `I`는 실제로 `me` 손짓을 씀 |
| B | 가리키기 표기: `IX-1`, `IX-2`, `IX-3`, `POSS-3` | ASL 관례와 맞음 | 모션 DB 이름을 따로 매핑해야 하고, 평가용 정답 글로스도 같은 규칙으로 써야 함 |

예시 (원문: "He helps his father.")
```json
{
  "signs": [
    {"gloss": "HE", "type": "word"},
    {"gloss": "HELP", "type": "word"},
    {"gloss": "HIS", "type": "word"},
    {"gloss": "FATHER", "type": "word"}
  ],
  "sentence_type": "statement"
}
```
- `HIS`는 모션 데이터가 아직 없다(PR #50 리뷰). 데이터가 없으면 `HE`로 대신할지도 황유민과 정한다.

## 3. 지문자(fingerspell) 규칙

지금 스키마는 `fingerspell`의 `gloss`에 숫자·하이픈도 허용한다(`^[A-Z][A-Z0-9-]*$`). 그리고 무엇을 지문자로 써도 되는지 정해져 있지 않다. PR #48 리뷰에서 어휘에 없는 일반 단어를 지문자로 돌려 어휘 제한을 피하는 경우(`ROW`, `SPOUT`)가 나왔다.

제안 (추천)
1. 지문자 `gloss`는 영어 철자 대문자만: `^[A-Z]+$` (숫자·하이픈 없음). 스키마에서 `type`별로 패턴을 나누거나, 워커 검사에서 막는다.
2. 지문자를 쓰는 경우는 두 가지뿐: (a) 이름(Geppetto, Pinocchio), (b) 어휘에도 없고 유사도 0.8 이상·같은 품사인 대체 단어도 없는 단어(지침서 3.7).
3. 두 단어 이름은 단어마다 따로: "Toy Land"는 원고에서 `TOY PLACE`(둘 다 어휘)로 옮긴다. 어휘에 없는 두 단어 이름이면 `fingerspell` 두 개.
4. 숫자: 원고에 숫자로 쓰인 곳은 없다. `one day`·`one morning`은 어휘 `ONE`으로 쓴다. 숫자 글자(`3`)가 들어오면 서버 정규화(신경호)에서 영어 단어로 바꾼다.
5. (b)로 쓴 지문자는 metrics에 남겨 평가 때 따로 센다 (5번 항목).

예시 (원문: "Pinocchio does not go to school.")
```json
{
  "signs": [
    {"gloss": "PINOCCHIO", "type": "fingerspell"},
    {"gloss": "NOT", "type": "word"},
    {"gloss": "GO", "type": "word"},
    {"gloss": "SCHOOL", "type": "word"}
  ],
  "sentence_type": "negation"
}
```

- 정할 것: 이름인지 아닌지를 메시지에 표시할지. 지금은 표시하지 않고, 이름 목록(책마다)으로 워커·평가에서 가린다고 제안한다. 메시지에 넣으려면 `signs[]`에 선택 필드가 필요해서 스키마 변경이다.

## 4. 합성 글로스와 모션 DB 이름 맞추기

- 한 손짓인데 영어로 두 단어인 것은 하이픈으로 묶는다: `WAKE-UP`. 붙여 쓰는 것은 붙인 채로 둔다: `EVERYDAY` (every day).
- `sign.gloss`의 `gloss` 값 = `sign.motion`의 `segments[].gloss` 값 = 모션 DB 조회 키. **세 곳이 같은 문자열**이어야 한다.
- 실제 모션 클립 이름은 다를 수 있다 (예: `SAY` → `mention`, `REAL` → `TRUE`, `I` → `me`). 이 대응은 `llm/vocab/vocab_sources.csv`의 `sign_variant` 열처럼 **어휘 목록 파일 한 곳에만** 두고, LLM은 글로스 이름만 쓴다.

| 안 | 내용 |
| --- | --- |
| A (추천) | 글로스 이름은 영어 대문자 단어(`SAY`), 클립 이름 대응은 모션 워커(황유민)가 어휘 파일로 처리 |
| B | 글로스 이름을 클립 이름과 똑같이 맞춤(`MENTION`) |

B는 LLM이 원문 `says`를 `MENTION`으로 옮겨야 해서 번역이 어색해지고 평가 정답 글로스도 헷갈린다.

## 5. 어휘 대체 기록 (0001의 4번과 연결)

지침서 3.7: 어휘 밖 단어는 유사도 0.8 이상·같은 품사면 가까운 단어로 바꾸고, 아니면 지문자. 대체는 metrics에 남기고 평가에서 따로 센다.

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | `sign.gloss`에는 바뀐 결과만 싣고, 대체 내역은 metrics `extra.substitutions`에만 남긴다 (`{"from": "SEA", "to": "OCEAN", "score": 0.86}`, 지문자로 간 단어는 `"to": null`) | 스키마 변경 없음, 지침서와 같음 | 뒤 단계(모션·아바타)는 대체 여부를 모름 |
| B | `signs[]`에 선택 필드 `source_word` 추가 | 디버깅 쉬움 | 스키마 변경, 모션 워커에는 필요 없는 정보 |

## 6. 감정 표정

지금 표정 정보는 `sentence_type` 4가지(평서·예/아니오 질문·의문사 질문·부정)뿐이다. 동화는 감정 문장이 많다("Pinocchio is scared and sad.").

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 메시지는 그대로. 아바타(김형준)가 `HAPPY`·`SAD`·`ANGRY`·`SCARED` 등 감정 글로스가 있으면 그 문장 표정을 정한다 | 스키마 변경 없음, 감정 단어는 이미 어휘에 있음 | 감정 단어 없이 감정이 있는 문장은 표정이 안 나옴 |
| B | `payload`에 선택 필드 `emotion` (enum: `neutral`, `happy`, `sad`, `angry`, `scared`, `surprised`)을 LLM이 채움 | 문장 단위로 표정을 줄 수 있음 | 스키마·프롬프트·평가 기준 추가 |

예시 (원문: "Pinocchio is scared and sad.")
```json
{
  "signs": [
    {"gloss": "PINOCCHIO", "type": "fingerspell"},
    {"gloss": "SCARED", "type": "word"},
    {"gloss": "SAD", "type": "word"}
  ],
  "sentence_type": "statement"
}
```

## 7. `sentence_type` 판단 기준

LLM과 평가 정답을 같은 기준으로 쓰기 위한 규칙 (추천)
- 느낌표·감탄은 `statement`. 동요 "How I wonder what you are!"는 WH 단어가 있어도 질문이 아니므로 `statement`.
- `not`이 있는 문장은 `negation` ("He does not listen."). 질문이면서 부정이면 질문 쪽을 우선한다 (TEAM DECISION NEEDED: 아바타 표정을 둘 다 줄 수 있으면 다시 정함).
- 인용문 안의 질문은 그 문장 기준: `"Where is your money?" says the fairy.` → 인용 부분 `YOUR MONEY WHERE`는 `wh_question`.
- 지금 원고 64문장에는 `yn_question`이 하나도 없다. 평가용 정답 100문장에는 4가지가 다 들어가게 고른다 (박은서).

예시 (원문: "How I wonder what you are!")
```json
{
  "signs": [
    {"gloss": "I", "type": "word"},
    {"gloss": "WONDER", "type": "word"},
    {"gloss": "YOU", "type": "word"},
    {"gloss": "WHAT", "type": "word"}
  ],
  "sentence_type": "statement"
}
```

예시 (원문: "Where is your money?")
```json
{
  "signs": [
    {"gloss": "YOUR", "type": "word"},
    {"gloss": "MONEY", "type": "word"},
    {"gloss": "WHERE", "type": "word"}
  ],
  "sentence_type": "wh_question"
}
```

## 8. 시간이 없는 문장의 `start_ms`·`end_ms`

`start_ms`·`end_ms`는 필수다. 노래·오디오·자막은 시간이 있지만, 라이브러리 동화 사전 변환과 카메라로 읽은 책 글자는 시간이 없다.

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 시간이 없으면 둘 다 `0`. 재생 순서는 `trace_id`와 0001 1번(책·페이지 단위)으로 정한다 | 스키마 변경 없음 | `0`이 "시간 없음"인지 "0초에 시작"인지 헷갈릴 수 있음 → 이 규칙을 README에 적는다 |
| B | 두 필드를 선택으로 바꾼다 | 뜻이 분명함 | 스키마 변경, 동요 쪽은 꼭 있어야 하는데 검사가 약해짐 |

## 확인 방법

이 문서의 예시 JSON 6개를 `llm/model_compare/compare.py`의 출력 검사(`GlossOutput`, 지금 스키마의 `signs`·`sentence_type` 규칙)와 `llm/vocab/vocab_100.csv` 어휘로 확인했다: 모두 통과, `word` 글로스는 모두 어휘 안, `fingerspell`은 이름(GEPPETTO, PINOCCHIO)뿐.

## 누구와 정하나

| 항목 | 정할 사람 |
| --- | --- |
| 1 어휘 제한 위치, 8 시간 없는 문장 | 김형준 (스키마) |
| 2 대명사, 3 지문자, 4 글로스 이름 | 황유민 (모션 DB) + 박은서 |
| 5 대체 기록 | 신경호 (metrics) + 박은서 |
| 6 감정 표정, 7 sentence_type | 김형준 (아바타 표정) + 박은서 |
