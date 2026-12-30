# 1차 콘텐츠·데이터·API 이용 조건 확인 (2026-12-28)

- 1차 프로토타입(1/22) 콘텐츠: 동화 **피노키오**, 동요 **반짝반짝 작은 별** (2026-12-28 김형준 확정)
- 아래는 공식 페이지를 읽고 정리한 것이며 법률 자문이 아니다. "해석"이라고 적은 것은 문서에 직접 적혀 있지 않은 팀의 판단이다.

## 한눈에 보기

| 항목 | 써도 되나 | 조건 |
| --- | --- | --- |
| 피노키오 글 | 된다 | 팀이 다시 쓴 `llm/vocab/texts/pinocchio.md`만 쓴다. 디즈니판 이름·그림, 최근 번역·삽화는 쓰지 않는다 |
| 작은 별 가사·곡 | 된다 | **녹음은 따로 권리가 있다.** 시연은 팀이 직접 부른 녹음(또는 그 영상)으로 한다 |
| ASL Citizen | 비상업 연구만 | 원본뿐 아니라 **고친 데이터도 나눠 주면 안 된다.** 끝나면 지운다 |
| WLASL | 학술·계산 용도만 | 상업 이용 금지 (C-UDA) |
| PopSign v2.1 | 된다 | CC BY 4.0, 출처를 적는다 |
| SignAlphaSet(지문자 A~Z) | 된다 | CC BY 4.0, 출처를 적는다. 손 모양이 맞는지 1/8까지 검수한다 |

## 콘텐츠

- **피노키오**: 원작자 Carlo Collodi(1826~1890). 참고한 영어 번역(Carol Della Chiesa, 1887~1972)은 Project Gutenberg에 "Public domain in the USA"로 올라 있다. 번역자가 1972년에 세상을 떠났으므로 **미국 밖에서는 번역문의 보호 기간이 남아 있을 수 있다**(해석). 그래서 번역문을 그대로 옮기지 않고, 줄거리로 새로 쓴 팀 원고만 쓴다. [Gutenberg #500](https://gutenberg.org/ebooks/500)
- **작은 별**: 가사는 Jane Taylor(1783~1824)의 "The Star"(1806), 곡은 1761년에 처음 출판된 프랑스 노래다. 둘 다 보호 기간이 끝났다(해석). [Wikipedia](https://en.wikipedia.org/wiki/Twinkle,_Twinkle,_Little_Star)

## 데이터셋

- **ASL Citizen** ([라이선스](https://www.microsoft.com/en-us/research/project/asl-citizen/dataset-license/), [권장 용도](https://www.microsoft.com/en-us/research/project/asl-citizen/recommended-use/))
  - 비상업·비수익 연구 목적만 된다. 데이터와 **수정한 데이터를 배포할 수 없다.**
  - 결과는 발표할 수 있다. 단, 원본의 상당 부분이 들어가면 안 된다.
  - 개인을 알아볼 수 있는 데이터는 연구가 끝나면 사본까지 지운다.
  - 해석: 여기서 뽑은 키포인트·모션 DB·동작 파일(JSON·GLB·FBX)도 "수정한 데이터"로 보고 저장소·공개 링크에 올리지 않는다. 아바타만 나오는 영상의 시연은 결과 발표로 본다. 수어자 얼굴이 나오는 비교 영상은 공개하지 않는다.
  - 권장 용도 페이지는 단어 영상을 이어 붙여 연속 수어를 다루는 것에 주의를 주고, 통역사를 대신한다고 내세우는 기술에는 쓰지 말라고 한다. 발표에서 한계로 밝힌다.
- **WLASL**: "academic and computational use only", 상업 이용 금지. [공식 페이지](https://dxli94.github.io/WLASL)
- **SignAlphaSet**: CC BY 4.0. 지문자 A~Z의 사진과 영상. 1차 지문자 9자(C E G H I N O P T)는 모두 멈춘 손 모양이라 여기서 먼저 쓴다. 황유민이 1/8까지 손 모양을 검수하고, 맞지 않는 글자는 팀이 직접 촬영한다. [공식 페이지](https://data.mendeley.com/datasets/8fmvr9m98w/3)
- **PopSign v2.1**: CC BY 4.0. 발표 자료에 출처를 적는다. [공식 페이지](https://signdata.cc.gatech.edu/view/datasets/popsign_v2_1/index.html)

## API 한도 (12/30 결정)

- **Claude API $300**: Max 구독자 3명이 매달 받는 API 크레딧 $100씩이다. [크레딧 규칙](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers)은 다음과 같다.
  - 구독 하나는 콘솔 조직 하나에만 연결된다. 세 크레딧은 합쳐지지 않으므로 **API 키도 조직마다 따로** 쓴다.
  - 남은 크레딧은 결제 주기가 끝나면 사라지고 다음 달로 넘어가지 않는다.
  - Claude Code 사용은 이 크레딧으로 내지 않는다. 크레딧이 떨어지면 자동 충전이나 추가 구매가 없는 한 요청이 멈춘다.
- **OpenAI API는 쓰지 않는다.** 동요 받아쓰기는 무료 로컬 Whisper(faster-whisper `small`)로 한다. 목소리만 넣었을 때 단어 오류율은 로컬 2.7%, `whisper-1` 0.9%였다([측정](../audio/whisper_poc/README.md)).
- **RunPod $100, AWS $220(30만 원)**: 신경호가 결제한다. EC2 월 한도 $20과 알림 $15는 AWS 한도 안의 세부 값이다.
- 12/28까지 기록에 남은 API 사용액은 약 $0.56이다(모델 비교 $0.11, 글로스 지시문 $0.38, Whisper $0.07). 실제 청구액은 각 콘솔에서 확인한다.

## 사용자 평가 (2/10~2/19, ASL 사용자 3~5명)

- 모집은 12/30부터 보류 중이다(김형준). 다시 시작하면 모집 글을 올리고 답하는 일은 사람이 한다.
- 참고 사례: 보스턴 대학교 LAVA Lab은 온라인 15~20분 참여에 $15 기프트 카드를 주고, 5세 전에 ASL을 배운 농인·난청 성인을 모집한다. [모집 페이지](https://sites.bu.edu/lavalab/asl-comprehension-online)
- TEAM DECISION NEEDED: 사례비를 줄지, 준다면 예산($15 기준 3~5명 $45~$75, API 예산과 별도).

모집 글 초안 (괄호는 채워서 쓴다):

> We are a student team in Korea building a research prototype: a 3D avatar that signs a short children's story and a nursery rhyme in ASL. We are looking for 3–5 Deaf or hard-of-hearing adults who are fluent in ASL to watch short videos online and tell us what is clear, what is wrong, and what feels unnatural. It takes about 20 minutes between Feb 10 and 19, 2027. (Compensation) The avatar is not meant to replace interpreters or Deaf storytellers, and critical feedback is very welcome. Contact: (team contact)
