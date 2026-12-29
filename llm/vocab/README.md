# 대상 어휘 100개 확정본 (피노키오 · 반짝반짝 작은별)

지침서 12/11~12/14 할 일 "대상 어휘 100개 선정"의 결과다. **2026-12-14 확정** (황유민 님 모션 데이터 확인 후).
이 폴더의 `vocab_100.csv`가 기준 파일이다. LLM 워커, 모션 쪽 출처 표 테스트(`motion/tests`), 스키마 테스트(#62)가 모두 이 파일을 읽는다.

## 파일
| 파일 | 내용 |
| --- | --- |
| `texts/pinocchio.md` | 동화 원고. Collodi 원작(1883, 퍼블릭 도메인)의 줄거리를 팀이 쉬운 문장으로 다시 씀. `## 숫자` = 책 한 쪽 |
| `texts/twinkle-twinkle-little-star.md` | 동요 가사. Jane Taylor "The Star"(1806, 퍼블릭 도메인) 첫 절. `## 숫자` = 한 줄 |
| `vocab_100.csv` | 어휘 100개: 글로스, 분류, 출처(story/song/both), 원고의 영어 형태, 메모 |
| `check_vocab.py` | 어휘가 원고를 얼마나 덮는지 확인하는 스크립트 (API 안 씀). 모션 데이터는 `motion/data/vocab_sources.csv`를 읽기만 한다 |
| `coverage.csv` | 문장별 확인 결과 (스크립트가 만듦, 줄바꿈 LF로 고정) |
| `synonyms.csv` | 어휘에 없는 단어를 비슷한 어휘로 바꾸는 유의어 목록 |
| `synonyms.py` | 유의어 목록을 읽고 잘못된 줄을 찾는 스크립트 (API 안 씀) |

단어별 모션 데이터 출처와 "글로스 → 실제 손짓 클립" 대응은 황유민 님 표 [`motion/data/vocab_sources.csv`](../../motion/data/vocab_sources.csv) 한 곳에만 둔다.

```bash
python -m llm.vocab.check_vocab
```

## 유의어 목록
유사도 0.8 기준 대신 쓴다. `multilingual-e5-small`에서는 어휘 100개끼리도 99.9%가 0.8을 넘어서 바꿔도 되는 단어를 가려낼 수 없다(2026-12-29 김형준 동의).
수어 뜻은 황유민이 단어마다 확인했다(2026-12-29).

| rule | 뜻 | 개수 |
| --- | --- | --- |
| `replace` | 단어만 보고 바꿔도 됨 (large → `BIG`) | 43 |
| `context` | 문장 뜻을 봐야 함. 지시문에 규칙으로 넣을 예정 (mad는 '화난'일 때만 `ANGRY`) | 7 |
| `keep` | 바꾸지 않음. 지문자로 씀 (lion은 `CAT`이 아님) | 14 |

- 목록에 없는 단어도 지문자로 쓴다.
- 원고에 나오는 단어(fairy → `WOMAN`, '~처럼'의 like → `SAME` 등)는 `vocab_100.csv`에 있어 여기에 넣지 않는다.
- 아직 LLM 워커에 연결하지 않았다(1/11~1/15 예정).

```bash
python -m llm.vocab.synonyms
```

## 확인 결과
- 어휘 100개, 중복 없음, 글로스 표기 규칙(`^[A-Z][A-Z0-9-]*$`) 모두 통과
- 원고 64문장(동화 58, 동요 6) 모두 내용어 100% 어휘 안 (지침 기준 80% 이상)
  - 관사·be동사·to·of·and·at·so·do 조동사는 글로스 규칙상 뺌, Geppetto·Pinocchio는 지문자
- 어휘 100개 중 `NO`를 뺀 99개가 원고에 한 번 이상 나옴. `NO`는 대답하는 "No."에만 쓰기로 해서(제안서 0003), 원고의 no 2곳(4쪽·12쪽)은 `NOT`으로 옮긴다

## 받은 목록에서 바꾼 것
- 받은 목록은 **97개**였다. 빈 3자리에 원고에 나오는데 어휘에 없던 단어를 넣었다: `HIS`(7번, 소유), `THEN`(3번, 이야기 순서), `FROM`(1번, from the wood)
- `IN`의 출처를 story → both로 고침 (동요 "in the sky"에도 나옴)
- `FAIRY`를 `WOMAN`으로 교체 (2026-12-14, 위 3번)

## 정한 것 (후보 때 "황유민 님과 정할 것" 1~5)
| # | 정할 것 | 결과 |
| --- | --- | --- |
| 1 | HIS·THEN·FROM 모션 데이터 | 모션 DB(P52)에 있음 (#58 출처 표: 31·34·37개) |
| 2 | 학습 영상이 적은 단어 | 모두 30개 이상으로 채움. SKY·HE·DONKEY는 PopSign 보충, FAIRY는 WOMAN으로 교체 (아래 3번) |
| 3 | 영상이 없거나 이름이 다른 단어 | **단어 교체**: `FAIRY` → `WOMAN` (2026-12-14, FAIRY 영상이 WLASL 3개뿐). 글로스 이름도 `WOMAN`이고, 원고의 fairy는 `WOMAN`으로 옮긴다. **같은 손짓, 데이터셋 이름만 다름** (글로스 이름은 그대로)(ASL-LEX 기준): `I`=ME, `REAL`=TRUE, `WAKE-UP`=AWAKE, `SHINE`=SHINY. `SAY`는 MENTION과 손짓이 달라 WLASL·PopSign의 SAY 영상을 씀 |
| 4 | 대명사 표기 | 영어 단어 그대로 `HE` `I` `YOU` `THEY` `MY` `YOUR` `HIS` (제안서 0002 2번). `vocab_100.csv` 메모의 IX 표기를 지움 |
| 5 | 확정본 위치 | `llm/vocab/`에 그대로 둔다. 동화 원고 머리말의 `motion/vocab/` 경로도 고침 |
