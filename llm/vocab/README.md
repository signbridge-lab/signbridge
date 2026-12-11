# 대상 어휘 100개 후보 (피노키오 · 반짝반짝 작은별)

지침서 12/11~12/14 할 일 "대상 어휘 100개 선정"의 후보 목록이다. **최종 확정은 황유민 님과 함께 한다** (모션 DB 글로스 이름과 맞춰야 함).

## 파일
| 파일 | 내용 |
| --- | --- |
| `texts/pinocchio.md` | 동화 원고. Collodi 원작(1883, 퍼블릭 도메인)의 줄거리를 팀이 쉬운 문장으로 다시 씀. `## 숫자` = 책 한 쪽 |
| `texts/twinkle-twinkle-little-star.md` | 동요 가사. Jane Taylor "The Star"(1806, 퍼블릭 도메인) 첫 절. `## 숫자` = 한 줄 |
| `vocab_100.csv` | 어휘 100개: 글로스, 분류, 출처(story/song/both), 원고의 영어 형태, 메모 |
| `vocab_sources.csv` | 단어별 모션 데이터 출처(ASL Citizen, WLASL)와 학습 영상 개수 |
| `check_vocab.py` | 어휘가 원고를 얼마나 덮는지 확인하는 스크립트 (API 안 씀) |
| `coverage.csv` | 문장별 확인 결과 (스크립트가 만듦) |

```bash
python -m llm.vocab.check_vocab
```

## 확인 결과
- 어휘 100개, 중복 없음, 글로스 표기 규칙(`^[A-Z][A-Z0-9-]*$`) 모두 통과
- 원고 64문장(동화 58, 동요 6) 모두 내용어 100% 어휘 안 (지침 기준 80% 이상)
  - 관사·be동사·to·of·and·at·so·do 조동사는 글로스 규칙상 뺌, Geppetto·Pinocchio는 지문자
- 어휘 100개 모두 원고에 한 번 이상 나옴

## 받은 목록에서 바꾼 것
- 받은 목록은 **97개**였다. 빈 3자리에 원고에 나오는데 어휘에 없던 단어를 후보로 넣었다:
  - `HIS` (7번, his father / his nose 등. 소유 표현)
  - `THEN` (3번, 이야기 순서)
  - `FROM` (1번, from the wood. 빼도 뜻이 남으므로 더 필요한 단어가 있으면 교체)
- `IN`의 출처를 story → both로 고침 (동요 "in the sky"에도 나옴)

## 황유민 님과 정할 것 (TEAM DECISION NEEDED)
1. **새 후보 3개(HIS, THEN, FROM)의 모션 데이터**: `vocab_sources.csv`에 아직 없다. 데이터가 없으면 다른 단어로 바꾸거나 빈자리로 둔다.
2. **학습 영상이 적은 단어**: FAIRY(3개, WLASL만), SKY(6개, WLASL만), DONKEY·HE(29개). 인식 모델과 자동 채점이 불안할 수 있다.
3. **대체 수어를 쓰는 단어** (손짓이 뜻과 맞는지 확인): I→me, SAY→mention, WAKE-UP→awake, SHINE→shiny, REAL→TRUE
4. **대명사 표기**: HE/I/YOU/THEY를 그대로 쓸지, IX 같은 가리키기 글로스로 쓸지 (`sign.gloss` 스키마 패턴 안에서)
5. **파일 위치**: 동화 원고 메모에는 어휘 목록 위치가 `motion/vocab/vocab_100.csv`로 적혀 있다. `motion/`은 황유민 님 폴더라 여기(`llm/vocab/`)에 후보로 두었다. 확정본을 어디에 둘지 정해야 한다.
