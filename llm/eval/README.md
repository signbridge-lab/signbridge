# llm/eval/ — 정답 글로스 100문장

- 담당: 박은서, 검토: 황유민
- LLM이 영어 문장을 글로스로 얼마나 잘 바꾸는지 채점할 때 쓰는 문제와 정답이다. 수어는 문장마다 답이 여러 개일 수 있어서 `accepted`에 적은 답도 정답으로 본다.
- **이 100문장은 번역 지식 베이스와 지시문 예시에 넣지 않는다.** 답을 미리 보여 주는 셈이라 점수가 부풀려진다.

`gloss_100.csv`의 칸

| 칸 | 뜻 |
| --- | --- |
| `sentence`, `meaning_ko` | 영어 문장과 뜻 |
| `gloss` | 정답 글로스 |
| `accepted` | 인정하는 다른 답. 여러 개면 ` / `로 나눈다 |
| `sentence_type` | `statement`, `yn_question`, `wh_question`, `negation` |
| `split` | `demo`: 피노키오 시연 문장 27개, `unseen`: 처음 보는 문장 73개. 점수를 나눠서 낸다 |
| `oov` | 어휘 100개와 유의어 목록으로 바꿀 수 없는 단어. 지문자로 쓴다 |
| `source` | 문장을 만든 방법 |
| `review` | 황유민의 검토 의견 |
| `synonyms_version` | 정답을 쓸 때 본 `synonyms.csv`의 날짜와 커밋 |

## 채점할 때 지킬 것

- 지문자는 `fs-SAILOR`처럼 쓴다. LLM 결과는 `gloss: SAILOR`, `type: fingerspell`이므로 앞에 `fs-`를 붙여서 비교한다.
- 목록에 없는 단어는 유의어 목록에 바꿀 단어가 있으면 그 단어, 없으면 지문자가 정답이다 ([제안서 0002](../../shared/schemas/proposals/0002-sign-gloss-format.md)의 3번).
- `synonyms.csv`를 고치면 정답을 다시 확인하고 `synonyms_version`도 바꾼다.

## 문장 고르기

- 동화 60개, 동요 40개. 모두 80% 이상을 어휘 100개로 표현할 수 있다. 정답 글로스의 단어로 세고, 이름은 깎지 않는다.
- 글은 팀 피노키오 원고이거나 팀이 새로 쓴 문장이다. 옛 동요 가사를 그대로 쓴 것은 4개뿐이다.

| 번호 | 동요 | 처음 나온 때 |
| --- | --- | --- |
| 89 | [Little Boy Blue](https://en.wikipedia.org/wiki/Little_Boy_Blue) | 1744년 무렵 (이 줄이 그때도 있었는지는 확인하지 못함) |
| 90 | [What Are Little Boys Made Of?](https://en.wikipedia.org/wiki/What_Are_Little_Boys_Made_Of%3F) | 1820년 무렵 |
| 97 | [Good Morning to All](https://en.wikipedia.org/wiki/Mildred_J._Hill) | 1893년. 가사를 쓴 Patty Hill은 1946년에 세상을 떠남 |
| 98 | [Little Jack Horner](https://en.wikipedia.org/wiki/Little_Jack_Horner) | 18세기 |

모두 보호 기간이 끝났다고 본다(팀의 해석이며 법률 자문이 아니다). 노래 녹음은 권리가 따로 있어서 여기에 넣지 않는다.
