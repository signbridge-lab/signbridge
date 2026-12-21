# 글로스 지시문 비교 PoC (SB-17, WBS 2.3.1)

같은 문장을 지시문(프롬프트) 여러 개로 글로스로 바꿔, 어느 지시문이 동화·동요에 맞는지 본다.
모델은 `claude-opus-5-5`, effort `medium`. 출력 검사(스키마·어휘)와 요금은 `llm/model_compare/compare.py`를 그대로 쓴다.

## 실행

```bash
pip install -r llm/requirements.txt
python -m llm.prompt_poc.compare_prompts --mock                          # 돈 안 드는 가짜 응답
python -m llm.prompt_poc.compare_prompts --set main --prompts A_basic,B_rules,C_lyrics
python -m llm.prompt_poc.compare_prompts --set negation --prompts C_neg
python -m pytest llm/prompt_poc
```

키는 저장소 루트 `.env`의 `LLM_API_KEY`에서 읽는다. 응답은 `.cache/`에, 결과 표는 `results/`에 저장된다(둘 다 커밋하지 않음).

## 지시문

| 이름 | 내용 |
|---|---|
| `A_basic` | 어휘 100개 안에서만 번역, 없는 단어는 지문자 |
| `B_rules` | A + 글로스 문법 규칙(관사·be동사 생략, 시간 먼저, 의문사 끝, 부정은 NOT) + 예시 2개 |
| `C_lyrics` | B + 가사 규칙(반복·옛말 풀어쓰기, 받아쓰기 오류를 문맥으로 바로잡기, 두 줄이 붙은 경우, "Why,"는 감탄일 수 있음) |
| `C_neg` | C + **NOT 위치 규칙**(아래) ← 기본 지시문으로 제안 |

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

### NOT 위치 규칙 확인 5문장 (`negation.json`, `C_neg`)

| id | 영어 | 글로스 | 종류 |
|---|---|---|---|
| neg-01 | The boy did not want to eat the bread. | `BOY NOT WANT EAT BREAD(fs)` | negation |
| neg-02 | The cat is not happy. | `CAT NOT HAPPY` | negation |
| neg-03 | I never go out at night. | `NIGHT I NOT GO OUT(fs)` | negation |
| neg-04 | Do you not want to go? | `YOU NOT WANT GO` | yn_question |
| neg-05 | The cat came, but the boy did not go. | `CAT COME BUT BOY NOT GO` | negation |

형식 5/5, 문장 종류 5/5, NOT 위치 5/5, 비용 $0.044. 문장 수가 적어서 정답 글로스 100문장(2.1.4)으로 다시 확인한다.

## 팀 확인 요청: NOT 위치 규칙 (제안)

> **NOT은 부정하는 단어 바로 앞에 둔다.** 동사가 있으면 동사 앞, be동사 문장처럼 동사가 없으면 형용사 앞.
> never·nothing·no·don't도 NOT으로 쓴다. 질문이면서 부정인 문장은 `sentence_type`을 질문 쪽(`yn_question`/`wh_question`)으로 둔다.

고른 이유:
- 뜻이 분명하다. NOT 바로 뒤 단어가 부정되는 단어라서, 긴 문장에서도 무엇을 부정하는지 헷갈리지 않는다.
- 영어 "did **not** want"와 순서가 같아 LLM이 일정하게 따른다(위 5/5).
- 아바타는 NOT 동작부터 고개 젓기 표정을 시작하면 된다.
- ASL에서는 문장 끝 NOT도 쓰이지만, 결과를 일정하게 하고 정답 글로스와 비교하기 쉽게 하려고 한 가지로 정했다.

확인할 것:
1. NOT 위치를 이 규칙으로 정해도 되는지 (김형준 님, 황유민 님)
2. 질문+부정 문장은 `sentence_type` 하나만 고를 수 있어 고개 젓기 표정이 빠진다. 질문 우선으로 해도 되는지, 아니면 스키마 변경 제안이 필요한지 (김형준 님)
3. never 같은 단어를 NOT으로 바꾸면 "절대"의 느낌이 약해진다. 괜찮은지

## 다른 팀 결정 거리
- MOTHER, HUNGRY, YESTERDAY, SING, BREAD, TREE 같은 기본 단어가 100단어에 없어 지문자로 나온다. 아이에게는 길고 어렵다. 어휘 보강 여부를 정해야 한다.
