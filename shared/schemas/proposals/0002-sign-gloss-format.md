# 0002. sign.gloss 글로스 형식 제안

- 작성: 박은서 (오디오·LLM), 2026-12-14
- 상태: **제안**. 확정은 스키마 담당 김형준이 12/25까지 한다.
- 스키마 파일(`topics/sign.gloss.schema.json`)은 **바꾸지 않았다**. 이 문서는 "이렇게 쓰자"는 제안이다.
- 기준 어휘: 피노키오·반짝반짝 작은별 어휘 100개 (`llm/vocab/vocab_100.csv`). 예시는 모두 두 원고의 문장이다.

## 한눈에 보기

| # | 정할 것 | 제안 | 한 줄 이유 | 스키마 변경 | 같이 정할 사람 |
| --- | --- | --- | --- | --- | --- |
| 1 | 100단어 제한을 어디서 검사하나 | LLM 워커가 검사 (스키마는 그대로) | 단어가 바뀌어도 스키마를 안 고쳐도 됨 | 없음 (#62에서 실행 시 검사로 반영) | 김형준 |
| 2 | 대명사를 어떻게 적나 | 영어 단어 그대로 `HE` `I` `YOU` `HIS` | 모션 데이터 이름과 바로 맞음 | 없음 | 황유민 |
| 3 | 지문자는 언제 쓰나 | 이름, 그리고 바꿀 단어가 없을 때만 | 어휘 제한을 피해 가는 것 방지 | #62에서 반영 (`fingerspell`은 `^[A-Z]+$`) | 황유민 |
| 4 | 두 단어짜리 손짓 이름 | 하이픈으로 묶기 `WAKE-UP` | 세 곳(글로스·모션·DB)이 같은 이름을 쓰게 | 없음 | 황유민 |
| 5 | 비슷한 단어로 바꾼 기록 | metrics에만 남김 | 지침서와 같고, 뒤 단계는 필요 없음 | #62에서 반영 (`metrics.payload.extra.substitutions`) | 신경호 |
| 6 | 감정 표정 | 글로스에 감정 단어가 있으면 그 표정 | 감정 단어가 이미 어휘에 있음 | 없음 | 김형준 |
| 7 | 문장 종류(`sentence_type`) 고르는 기준 | 아래 규칙 4개 | LLM과 평가 정답이 같은 기준을 쓰게 | 없음 | 김형준 |
| 8 | 시간이 없는 문장의 `start_ms`·`end_ms` | 둘 다 `0` | 동화·카메라 글자는 시간이 없음 | 없음 (#62에서 스키마 설명에 반영) | 김형준 |

**제안 당시 8개 모두 스키마를 바꾸지 않는 안이었다.** 스키마 초안 v2(#62)가 3번(지문자 패턴)과 5번(metrics 형식)을 스키마에 넣었고, 1·8번은 실행 시 검사와 설명으로 반영했다. 나중에 부족하면 각 항목의 "다른 선택지"로 넘어갈 수 있다.

## 먼저: 글로스 변환이란

글로스는 수어 손짓의 이름을 영어 대문자로 적은 것이다. LLM 워커는 영어 문장을 **수어 문장으로 번역**해서 손짓 이름의 목록으로 내보낸다. 영어를 대문자로 바꾸기만 하는 것이 아니다.

| 하는 일 | 원고 문장 | 글로스 |
| --- | --- | --- |
| 관사(a, the)·be동사(is, are) 빼기 | Geppetto **is an** old man. | `GEPPETTO OLD MAN` |
| 100단어 중 맞는 단어로 | Pinocchio jumps into the **sea**. | `PINOCCHIO JUMP IN OCEAN` |
| 손짓이 없으면 비슷한 손짓으로 | A **cricket** talks to Pinocchio. | `BUG TALK PINOCCHIO` |
| 이름은 지문자(알파벳 손가락 글자)로 | **Pinocchio** | `PINOCCHIO` (`fingerspell`) |
| 수어 어순 (의문사는 끝에) | **Where** is your money? | `YOUR MONEY WHERE` |
| 문장 종류 정하기 | He does **not** listen. | `negation` → 아바타가 부정 표정 |
| 노래 가사는 쉬운 뜻으로 풀기 | **Twinkle**, twinkle, little star | `SHINE SMALL STAR` |
| 두 단어를 한 손짓으로 | Pinocchio **wakes up**. | `PINOCCHIO WAKE-UP` |

그래서 영어 단어 수와 글로스 수, 단어 순서가 다를 수 있다. 자세한 번역 규칙(약 20개)은 번역 RAG 지식 베이스(`llm/rag/kb/`, 12/19~1/1)에서 정한다. 이 문서는 **결과 메시지의 모양**만 다룬다.

## 메시지 모양 (지금 스키마 그대로)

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

| 칸 | 뜻 |
| --- | --- |
| `signs` | 손짓을 순서대로 담은 목록 (1개 이상) |
| `gloss` | 손짓 이름. 대문자, 숫자, 하이픈만 |
| `type` | `word` = 100단어 안의 손짓, `fingerspell` = 지문자 |
| `sentence_type` | 문장 종류 4가지. 아바타 표정이 달라진다 |
| `start_ms`, `end_ms` | 문장의 시작·끝 시간(밀리초) |

(위 칸들은 공통 봉투의 `payload` 안에 들어간다.)

---

## 1. 100단어 제한을 어디서 검사하나

- **문제**: `type: word`의 글로스는 100단어 안에 있어야 한다. 지금 스키마는 "대문자인지"만 보고 100단어인지는 보지 않는다.
- **제안**: 스키마는 그대로 둔다. LLM 워커가 보내기 전에 100단어 목록으로 검사하고, 모션 워커도 받을 때 한 번 더 본다.
- **좋은 점**: 단어를 하나 바꿀 때마다 스키마를 고치고 승인받지 않아도 된다.
- **아쉬운 점**: 스키마 검사만으로는 100단어 밖의 단어를 못 잡는다. 그래서 두 워커가 꼭 같은 목록 파일을 써야 한다.
- **다른 선택지**: 스키마에 100단어 목록을 직접 넣는다. 한 곳에서 다 잡히지만, 단어가 바뀔 때마다 스키마 PR이 필요하다.
- **함께 정할 것**
  - 어휘 목록 확정본의 위치: 지금은 `llm/vocab/vocab_100.csv`. 원고 머리말에는 `motion/vocab/`으로 적혀 있다 (박은서·황유민).
  - 스키마 정식 예시 `examples/valid/sign.gloss.json`의 `LAMB`는 100단어에 없다. 어휘가 확정되면 원고 문장으로 바꾸자.

## 2. 대명사를 어떻게 적나

- **문제**: 원고에 he(18번), his·they(각 7번), I·you(각 4번), my·your(각 2번)가 나온다. 전문 수어 글로스는 "가리키기"를 `IX-3`처럼 적기도 한다.
- **제안**: 영어 단어 그대로 적는다: `HE` `I` `YOU` `THEY` `MY` `YOUR` `HIS`.
- **좋은 점**: LLM이 헷갈리지 않고, 모션 데이터 이름(he, me, you, they, my, your)과 바로 맞는다.
- **아쉬운 점**: 전문 표기와 다르다. `I`는 실제로 `me` 손짓을 쓴다(4번 참고).
- **다른 선택지**: `IX-1`, `IX-3`, `POSS-3`처럼 전문 표기를 쓴다. 이 경우 모션 이름 대응과 평가 정답도 같은 규칙으로 써야 한다.
- **함께 정할 것**: `HIS`는 모션 데이터가 아직 없다. 없으면 `HE`로 대신할지 황유민과 정한다.

예시 — "He helps his father."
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

## 3. 지문자는 언제 쓰나

- **문제**: 지금은 무엇이든 지문자로 보낼 수 있다. 모델 비교(PR #48)에서 100단어에 없는 일반 단어를 지문자로 돌려 제한을 피하는 경우가 있었다 (`ROW`, `SPOUT`).
- **제안**
  1. 지문자는 두 경우에만 쓴다.
     - 이름 (Geppetto, Pinocchio)
     - 100단어에도 없고, 바꿀 만한 비슷한 단어도 없는 단어 (유사도 0.8 이상·같은 품사가 없을 때, 지침서 기준)
  2. 지문자 글로스는 영어 철자 대문자만 쓴다. 숫자·하이픈은 쓰지 않는다.
  3. 두 단어 이름은 단어마다 따로 쓴다. "Toy Land"는 둘 다 어휘에 있어서 `TOY PLACE`로 옮긴다.
  4. 숫자: "one day"는 어휘 `ONE`을 쓴다. 숫자 글자(`3`)는 서버 정리 단계(신경호)에서 영어 단어로 바꾼다.
  5. 이름이 아닌 지문자는 metrics에 남겨 평가 때 따로 센다.
- **검사 방법**: 메시지 모양은 바꾸지 않는다. 책마다 "이름 목록"을 두고 LLM 워커와 평가 스크립트가 이름인지 가린다.

예시 — "Pinocchio does not go to school."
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

## 4. 두 단어짜리 손짓과 이름 맞추기

- **제안**
  - 영어로 두 단어인데 손짓이 하나면 하이픈으로 묶는다: `WAKE-UP` (wakes up).
  - 원래 붙여 쓰는 말은 붙인 채로 둔다: `EVERYDAY` (every day).
  - 글로스 이름은 세 곳에서 똑같아야 한다.
    - `sign.gloss`의 `gloss`
    - `sign.motion`의 `segments[].gloss`
    - 모션 DB에서 손짓을 찾는 이름
- **실제 손짓 클립 이름이 다를 때**: 예를 들어 `SAY`는 `mention` 클립, `REAL`은 `TRUE` 클립, `I`는 `me` 클립을 쓴다. 이 대응은 어휘 목록 파일 한 곳(`vocab_sources.csv`의 `sign_variant`처럼)에만 두고, 모션 워커가 처리한다. LLM은 글로스 이름만 쓴다.
- **다른 선택지**: 글로스 이름을 클립 이름에 맞춘다(`MENTION`). 그러면 LLM이 "says"를 `MENTION`으로 옮겨야 해서 번역과 평가가 헷갈린다.

## 5. 비슷한 단어로 바꾼 기록

- **문제**: 지침서는 100단어 밖의 단어를 비슷한 단어로 바꾸거나 지문자로 쓰고, 그 기록을 남겨 평가 때 따로 세라고 한다.
- **제안**: `sign.gloss`에는 바뀐 결과만 싣는다. 바꾼 기록은 metrics(처리 기록 메시지)에만 남긴다.
  ```text
  "substitutions": [{"from": "SEA", "to": "OCEAN", "score": 0.86}]
  ```
  지문자로 간 단어는 `"to": null`로 남긴다.
- **좋은 점**: 스키마 변경이 없고 지침서와 같다.
- **아쉬운 점**: 모션·아바타 쪽은 바뀐 단어인지 모른다. 지금은 알 필요가 없다.
- **다른 선택지**: `signs` 항목에 원래 영어 단어(`source_word`)를 같이 싣는다. 스키마 변경이 필요하다.

## 6. 감정 표정

- **문제**: 지금 메시지의 표정 정보는 `sentence_type` 4가지뿐이다. 동화는 감정 문장이 많다.
- **제안**: 메시지는 그대로 둔다. **글로스에 감정 단어가 있으면 아바타가 그 문장을 그 표정으로 한다.**
  - 100단어 중 감정 단어 9개: `HAPPY` `SAD` `ANGRY` `SCARED` `SURPRISE` `SORRY` `LOVE` `SMILE` `CRY`
  - 아바타 쪽에 "감정 단어 → 표정" 표 하나만 있으면 된다.
- **아쉬운 점**
  1. 감정 단어가 없으면 표정도 없다. "They take his money and run."은 슬픈 장면이지만 보통 표정이 된다.
  2. 감정 단어가 두 개면(`SCARED SAD`) 어떻게 할지 정해야 한다. 예: 앞의 것을 쓴다.
  3. 문장 종류 표정과 겹칠 수 있다. "Pinocchio is not happy."처럼 부정문과 감정이 같이 있으면 무엇을 먼저 할지 정해야 한다.
- **참고**: 감정 단어 손짓 자체에는 사람 영상의 표정이 들어 있을 수 있다. 그 표정은 그 단어 순간에만 나오니, 이 제안은 그 표정을 문장 전체로 늘리는 것이다. 모션 데이터를 보고 김형준·황유민이 확인한다.
- **다른 선택지**: LLM이 문장마다 `emotion`(예: `sad`)을 따로 붙인다. 감정 단어가 없는 문장도 표정을 줄 수 있지만, 스키마·프롬프트·평가 기준이 늘어난다. 이 제안으로 먼저 해 보고 부족하면 넘어가자.

예시 — "Pinocchio is scared and sad."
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

## 7. 문장 종류(`sentence_type`) 고르는 기준

LLM과 평가 정답(사람이 쓰는 정답 글로스)이 같은 기준을 쓰도록 4가지를 제안한다.

1. 느낌표(감탄)는 `statement`다. 동요 "How I wonder what you are!"는 의문사가 있어도 질문이 아니라 `statement`다.
2. `not`이 있으면 `negation`이다 ("He does not listen."). 질문이면서 부정이면 질문을 먼저 한다. 아바타가 두 표정을 같이 할 수 있으면 다시 정한다.
3. 따옴표 안의 질문은 그 부분만 본다. `"Where is your money?" says the fairy.`에서 `YOUR MONEY WHERE`는 `wh_question`이다.
4. 지금 원고 64문장에는 예/아니오 질문(`yn_question`)이 없다. 평가용 정답 100문장에는 4가지가 다 들어가게 고른다 (박은서).

예시 — "How I wonder what you are!"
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

예시 — "Where is your money?"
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

- **문제**: 두 칸은 꼭 있어야 한다. 노래·오디오·자막은 시간이 있지만, 라이브러리 동화(미리 변환)와 카메라로 읽은 책 글자는 시간이 없다.
- **제안**: 시간이 없으면 둘 다 `0`으로 보낸다. 재생 순서는 `trace_id`와 책·페이지 정보(0001의 1번)로 정한다.
- **아쉬운 점**: `0`이 "시간 없음"인지 "0초에 시작"인지 헷갈릴 수 있다. 이 규칙을 스키마 README에 적어 둔다.
- **다른 선택지**: 두 칸을 꼭 있어야 하는 칸에서 빼서 선택으로 바꾼다. 뜻은 분명하지만, 노래 쪽은 시간이 꼭 필요한데 검사가 약해진다.

---

## 확인한 것

- 이 문서의 예시 JSON 6개는 지금 스키마의 `signs`·`sentence_type` 규칙(`llm/model_compare/compare.py`의 `GlossOutput`)을 모두 통과한다.
- `word` 글로스는 모두 100단어 안이고, `fingerspell`은 이름(GEPPETTO, PINOCCHIO)뿐이다.
- "글로스 변환이란" 표의 글로스도 모두 100단어와 이름만 쓴다.

## 관련 문서

- 지침서 3.6(메시지 형식), 3.7(어휘 제한·대체·지문자)
- `proposals/0001-open-questions.md`: 책·페이지 단위(1번), metrics payload(4번), 어휘 enum(7번)
- `llm/vocab/README.md`: 어휘 100개 후보와 확인 결과
