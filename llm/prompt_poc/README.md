# 글로스 지시문 비교 PoC (SB-17, WBS 2.3.1)

같은 문장을 지시문(프롬프트) 여러 개로 글로스로 바꿔, 어느 지시문이 동화·동요에 맞는지 본다.
모델은 `claude-opus-5-5`, effort `medium`. 출력 검사(스키마·어휘)와 요금은 `llm/model_compare/compare.py`를 그대로 쓴다.

## 실행

```bash
pip install -r llm/requirements.txt
python -m llm.prompt_poc.compare_prompts --mock                          # 돈 안 드는 가짜 응답
python -m llm.prompt_poc.compare_prompts --set main --prompts A_basic,B_rules,C_lyrics
python -m llm.prompt_poc.compare_prompts --set negation --prompts C_neg
python -m llm.prompt_poc.compare_prompts --set dialogue --prompts C_neg,C_order
python -m pytest llm/prompt_poc
```

키는 저장소 루트 `.env`의 `LLM_API_KEY`에서 읽는다. 응답은 `.cache/`에, 결과 표는 `results/`에 저장된다(둘 다 커밋하지 않음).

## 지시문

| 이름 | 내용 |
|---|---|
| `A_basic` | 어휘 100개 안에서만 번역, 없는 단어는 지문자 |
| `B_rules` | A + 글로스 문법 규칙(관사·be동사 생략, 시간 먼저, 의문사 끝, 부정은 NOT) + 예시 2개 |
| `C_lyrics` | B + 가사 규칙(반복·옛말 풀어쓰기, 받아쓰기 오류를 문맥으로 바로잡기, 두 줄이 붙은 경우, "Why,"는 감탄일 수 있음) |
| `C_neg` | C + **NOT 위치 규칙**(아래) |
| `C_order` | C_neg + **대화 순서 규칙**(아래) ← 기본 지시문으로 제안. 12/31에 실제 모델로 시험함 |

## 결과 (2026-12-20)

### 기본 10문장 (`sentences.json`: 동화 5 + Whisper가 받아 적은 가사 5)

| 지시문 | 형식 통과 | 어휘 밖 단어 | 문장 종류 | 비용 | 평균 시간 |
|---|---|---|---|---|---|
| A_basic | 10/10 | 0 | 9/10 | $0.083 | 2.6초 |
| B_rules | 10/10 | 0 | 9/10 | $0.127 | 3.9초 |
| C_lyrics | 10/10 | 0 | 9/10 | $0.125 | 3.4초 |

- 문장 종류 1개는 셋 다 같은 문장이다("when he nothing shines upon"). 모델은 부정문으로 봤고 기대값은 평서문으로 적었다. 부정문으로 보는 쪽도 맞아서 기대값을 다시 정해야 한다.
- 받아쓰기 오류 `slaying`(→ sleighing)은 A부터 셋 다 `SLEIGH`로 바로잡았다.
- 선생님의 대답 "Why Mary loves the lamb you know"는 셋 다 질문이 아닌 평서문으로 처리했다.
- 반복 가사("school one day, school one day…")는 **C만** 한 번으로 줄였다.
- 두 줄이 붙은 가사는 셋 다 뜻을 섞었다. 지시문으로는 해결되지 않으므로 노래 파이프라인에서 Whisper 문장 구간(segment) 단위로 끊어서 넘긴다.
- NOT 위치가 지시문마다 달랐다: A `BOY BREAD EAT WANT NOT`, B `BOY NOT WANT EAT BREAD`, C `BOY WANT NOT EAT BREAD`(C는 "안 먹기를 원한다"로 뜻이 바뀜). → 아래 규칙을 추가했다.

### NOT 위치 규칙 확인 8문장 (`negation.json`, `C_neg`, 2026-12-28)

| id | 영어 | 글로스 | 종류 |
|---|---|---|---|
| neg-01 | The boy did not want to eat the bread. | `BOY NOT WANT EAT BREAD(fs)` | negation |
| neg-02 | The cat is not happy. | `CAT NOT HAPPY` | negation |
| neg-03 | I never go out at night. | `NIGHT I NOT GO` | negation |
| neg-04 | Do you not want to go? | `YOU NOT WANT GO` | yn_question |
| neg-05 | The cat came, but the boy did not go. | `CAT COME BUT BOY NOT GO` | negation |
| neg-06 | The fox has no home. | `FOX NOT HAVE HOME` | negation |
| neg-07 | No books! | `NOT BOOK` | negation |
| neg-08 | No, I am sad. | `NO I SAD` | statement |

형식 8/8, 문장 종류 8/8, NOT 위치 8/8, 비용 $0.076. neg-06~08은 `NO`/`NOT` 나누기를 더하면서 새로 넣었다. neg-03은 12월 지시문에서 `GO OUT(fs)`였는데 이번에는 `OUT`이 빠졌다. 문장 수가 적고 한 번씩만 돌렸으므로 정답 글로스 100문장(2.1.4)으로 다시 확인한다.

### 대화 순서 규칙 확인 (2026-12-31, `C_neg`와 `C_order` 비교)

| 묶음 | 확인한 것 | C_neg | C_order |
|---|---|---|---|
| 기본 10문장 (`main`) | 형식 / 문장 종류 | 10/10 / 9/10 | 10/10 / 9/10 |
| 부정 8문장 (`negation`) | 형식 / 문장 종류 / NOT 위치 | 8/8 / 8/8 / 8/8 | 8/8 / 8/8 / 8/8 |
| 대화 7문장 (`dialogue.json`) | 형식 / 문장 종류 / 기대 글로스와 같음 | 7/7 / 7/7 / 7/7 | 7/7 / 7/7 / 7/7 |

- `C_order`를 써도 기본 문장과 부정 문장의 점수는 그대로다. 어휘 밖 단어는 두 지시문 모두 0개다.
- **대화 7문장은 순서 규칙이 없는 `C_neg`도 모두 맞혔다.** 이 문장들로는 규칙을 더한 효과를 확인할 수 없다. 규칙은 팀이 정한 순서를 분명히 적어 두는 뜻으로 남긴다.
- 25문장 가운데 글로스가 다른 것은 1개다(lyric-05). `C_neg`는 `ONE DAY AGO(fs)`, `C_order`는 `FEW(fs) DAY AGO(fs)`로 옮겼다.
- 문장 종류가 다른 1개는 12/20과 같은 문장이다(lyric-01, 모델은 부정문으로 봄).
- 한 번씩만 돌렸다. 비용은 새로 부른 40번에 $0.495다. `C_neg`의 부정 8문장은 전에 저장한 답을 썼고, 두 묶음에 모두 있는 1문장(story-04, neg-01)은 같은 답을 함께 썼다.

## NOT 위치 규칙 (2026-12-28 기준)

#102에서 김형준 님과 맞춘 내용이다. 제안서 [0003](../../shared/schemas/proposals/0003-negation-and-question.md)에 정리돼 있고, 황유민 님 모션 확인을 거쳐 1/15 스키마 확정 때 최종으로 정한다.

> **NOT은 부정하는 단어 바로 앞에 둔다.** 동사가 있으면 동사 앞, be동사 문장처럼 동사가 없으면 형용사 앞, 둘 다 없으면 명사 앞.
> never·nothing·don't도 NOT으로 쓴다. **`no`는 나눠 쓴다**: 대답하는 "No."는 `NO`, 문장 속 부정은 `NOT`. 질문이면서 부정인 문장은 `sentence_type`을 질문 쪽(`yn_question`/`wh_question`)으로 둔다.

고른 이유:
- 뜻이 분명하다. NOT 바로 뒤 단어가 부정되는 단어라서, 긴 문장에서도 무엇을 부정하는지 헷갈리지 않는다.
- 영어 "did **not** want"와 순서가 같아 LLM이 일정하게 따른다(위 8/8).
- 아바타는 NOT 동작부터 고개 젓기 표정을 시작하면 된다.
- ASL에서는 문장 끝 NOT도 쓰이지만, 결과를 일정하게 하고 정답 글로스와 비교하기 쉽게 하려고 한 가지로 정했다.

| 영어 | 글로스 |
|---|---|
| The woman has no book. | `WOMAN NOT HAVE BOOK` |
| No toys! | `NOT TOY` |
| No. (대답) | `NO` |

맞춘 것 (0003):
- 질문+부정 문장은 질문 종류로 두고, 고개 젓기는 아바타가 `NOT` 글로스를 보고 붙인다.
- never를 NOT으로 바꿔 약해지는 "절대"의 느낌은 1차 뒤에 다시 본다.

## 대화 순서 규칙 (2026-12-31)

황유민 님의 의견을 바탕으로 김형준 님이 정했다(#218, #224). ASL 사용자 검수에서 바뀔 수 있다.

- 말하는 사람을 먼저: "I am sorry," he says. → `HE SAY I SORRY`
- 부르는 말도 앞에: "I love you, my son," says Geppetto. → `fs-GEPPETTO SAY MY SON I LOVE YOU`

LLM 워커의 지시문은 `C_order`에서 시작한다. 지시문 예시에는 평가용 정답 100문장을 쓰지 않는다.

## 다른 팀 결정 거리
- MOTHER, HUNGRY, YESTERDAY, SING, BREAD, TREE 같은 기본 단어가 100단어에 없어 지문자로 나온다. 아이에게는 길고 어렵다. 어휘 보강 여부를 정해야 한다.
