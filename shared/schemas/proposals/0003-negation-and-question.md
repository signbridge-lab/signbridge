# 0003. NOT 위치와 "질문 + 부정" 문장의 표정

- 작성: 김형준 (스키마·아바타), 2026-12-21. 이슈 #102, 질문 출처 PR #101 (박은서 SB-17 PoC)
- 상태: **제안**. NOT 위치는 황유민(모션), 표정 처리 방식은 박은서(LLM)와 맞춘 뒤 1/15 스키마 확정 때 정한다.
- 스키마 파일(`topics/sign.gloss.schema.json`)은 **바꾸지 않는다**. 이 문서는 "이렇게 쓰자"는 제안이다.

## 한눈에 보기

| # | 정할 것 | 제안 | 스키마 변경 | 같이 정할 사람 |
| --- | --- | --- | --- | --- |
| 1 | NOT을 어디에 두나 | 부정하는 단어 바로 앞 (#101 제안 그대로) | 없음 | 황유민 |
| 2 | 질문이면서 부정인 문장 | `sentence_type`은 질문, 고개 젓기는 아바타가 `NOT` 글로스를 보고 붙인다 | 없음 | 박은서 |
| 3 | never·nothing·no | 1차는 NOT 하나로 (#101 제안 그대로) | 없음 | 박은서 |
| 4 | 실행 시 검사 | `negation`이면 `signs`에 `NOT`이 꼭 있어야 한다 | 없음 (LLM 워커 검사) | 박은서 |

## 1. NOT 위치: 부정하는 단어 바로 앞

- **제안**: #101의 규칙을 그대로 쓴다. 동사가 있으면 동사 앞, 없으면 형용사 앞. 예: `BOY NOT WANT EAT BREAD`, `CAT NOT HAPPY`.
- **아바타 쪽 이유**: 고개 젓기(부정 표정)는 `NOT` 손짓에서 시작해 **부정되는 말이 끝날 때까지** 이어 간다. NOT이 늘 그 말 바로 앞에 있으면 "어디서 시작해 어디까지"를 글로스 순서만으로 알 수 있다. 문장 끝 NOT(`BOY BREAD EAT WANT NOT`)이면 시작점을 따로 알려 줘야 한다.
- **황유민 확인**: `NOT` 모션 클립(어휘 `llm/vocab/vocab_100.csv`의 `NOT`)이 앞뒤 손짓과 자연스럽게 이어지는지.

## 2. 질문 + 부정: 스키마는 그대로, 표정은 겹쳐서

- **문제**: "Do you not want to go?"는 질문이면서 부정이다. `sentence_type`은 하나만 고를 수 있어 0002 7번대로 질문을 고르면 고개 젓기가 빠진다.
- **제안**: 스키마를 바꾸지 않는다.
  1. `sentence_type`은 0002 7번 그대로 **질문 우선**(`yn_question`/`wh_question`).
  2. 아바타는 `signs`에 `NOT`이 있으면 **문장 종류와 상관없이** `NOT`부터 부정이 끝나는 곳까지(아래 "고개 젓기를 멈추는 곳") 고개 젓기를 더한다. 눈썹(질문: 올림/찌푸림)과 고개(부정: 젓기)는 얼굴의 다른 부분이라 같이 할 수 있다.
  3. 그래서 `negation`은 "질문이 아닌 부정문"이라는 뜻이 된다.
- **좋은 점**: 이미 글로스에 있는 정보(`NOT`)를 쓰므로 필드를 늘리지 않는다. LLM이 실수로 `sentence_type`을 잘못 골라도 `NOT`만 있으면 고개 젓기는 나온다.
- **다른 선택지**: `sign.gloss.payload`에 `negated: boolean`(선택)을 더한다. 뜻은 분명하지만 `NOT`과 정보가 겹치고, 둘이 서로 다를 때 무엇을 믿을지 또 정해야 한다. 2번 안으로 해 보고 부족하면 넘어간다.

예시 — "Do you not want to go?"
```json
{
  "signs": [
    {"gloss": "YOU", "type": "word"},
    {"gloss": "NOT", "type": "word"},
    {"gloss": "WANT", "type": "word"},
    {"gloss": "GO", "type": "word"}
  ],
  "sentence_type": "yn_question",
  "start_ms": 0,
  "end_ms": 0
}
```
→ 아바타: 문장 전체 눈썹 올림(yn_question) + `NOT`부터 끝까지 고개 젓기.

**고개 젓기를 멈추는 곳** (2026-12-28 추가, 박은서 질문 #102)

- `NOT`부터 시작해 **다음 `BUT` 바로 앞**까지 젓는다. `BUT`이 없으면 문장 끝까지다.
- `BUT` 뒤에 `NOT`이 또 나오면 그 `NOT`부터 다시 젓는다.
- 예: `I NOT HAPPY BUT YOU HAPPY` → `NOT HAPPY`에서만 젓고, `BUT YOU HAPPY`는 젓지 않는다.
- 어휘 100개의 접속어 가운데 뜻을 뒤집는 것은 `BUT`뿐이라 1차는 이것만 본다. 문장 앞의 `BUT`(`BUT PINOCCHIO NOT GO SCHOOL`)은 `NOT`보다 앞이라 영향이 없다.

## 3. never·nothing·no → NOT

- **제안**: 1차(1/22)는 #101대로 모두 `NOT`. "절대"의 느낌은 고개 젓기를 조금 크게 하는 정도로 아바타에서 보완할 수 있는지 1차 뒤에 본다.
- **`NO`와 `NOT` 나누기** (2026-12-28 추가, 박은서 질문 #102): 대답하는 "No."는 `NO`, 문장 속 부정(no bread)은 `NOT`으로 쓴다. 아바타는 `NO`에서도 고개를 젓되 **`NO` 손짓을 하는 동안만** 젓고 뒤 단어로 이어 가지 않는다. `NO`만 있는 대답은 `sentence_type`이 `statement`여도 된다(4번 검사는 `negation`에만 적용).
- 어휘에 `NEVER`·`NOTHING`을 더할지는 어휘 보강 논의(#101 4번)와 같이 정한다.

## 4. 실행 시 검사 (LLM 워커)

- `sentence_type == "negation"`인데 `signs`에 `NOT`이 없으면 한 번 다시 생성한다. 다시 생성해도 같으면 `statement`로 고쳐 보낸다(메시지는 스키마상 정상이므로 `dead.letter`로 보내지 않는다).
- 고친 기록은 LLM 단계 metrics(`stage=llm`, `event=done`)의 `extra`에 0002 5번의 `substitutions`와 나란히 남긴다(키 이름 제안, `extra`는 알려진 키 외 자유라 스키마 변경 없음):
  ```json
  "extra": {
    "substitutions": [{"from": "Geppetto", "to": null}],
    "sentence_type_fix": {"from": "negation", "to": "statement", "reason": "no_not_gloss", "regenerated": true}
  }
  ```
  `reason` 값은 우선 `no_not_gloss` 하나. 서버는 `sentence_type_fix` 개수로 집계한다. 1/15 확정 때 metrics 스키마의 알려진 키로 올릴지 신경호와 정한다.
- 스키마로 막지 않는 이유: 0002 1번처럼 글로스 내용 검사는 실행 시 검사에서 한다.

## 0002와의 관계

0002 7번 2항("질문이면서 부정이면 질문을 먼저 한다. 아바타가 두 표정을 같이 할 수 있으면 다시 정한다")의 뒷부분에 대한 답이다. 이 제안이 확정되면 0002 7번 2항 끝에 "→ 0003: 아바타가 `NOT`을 보고 고개 젓기를 더한다"를 붙인다.
