# 동요 받아쓰기 PoC (SB-17, WBS 2.2.1·2.2.2)

유튜브 동요 → 소리만 받기(yt-dlp) → 반주 빼기(Demucs) → 받아쓰기(Whisper) 흐름을 노트북에서 시험한다.
Whisper는 무료 로컬 버전(faster-whisper `small`, CPU, int8)을 썼다. Whisper API(유료)와의 비교는 팀 키를 받은 뒤에 한다.

## 실행

```bash
pip install -r audio/whisper_poc/requirements.txt
cd audio/whisper_poc
python fetch_songs.py                                   # work/source/*.wav
python -m demucs -n htdemucs -o work/separated work/source/*.wav
python transcribe.py small                              # work/transcripts/*.json
python score.py small                                   # 정답 가사와 비교 (WER)
python check_timing.py                                  # 단어 시간 점검, 확인용 삑 소리 파일
```

`work/`는 커밋하지 않는다. **시험이 끝나면 `work/` 폴더를 지운다**(유튜브 규칙: 연구용, 처리 후 바로 삭제, 저장·재배포 금지).

## 시험 곡

저작권이 끝난 동요 3곡. `lyrics/`의 정답 가사는 영상을 직접 들으며 확인했다.

| 곡 | 정답 단어 수 |
|---|---|
| Twinkle Twinkle Little Star | 96 |
| Jingle Bells (1절·2절·후렴) | 172 |
| Mary Had a Little Lamb | 178 |

Jingle Bells 영상은 설명에 음원 저작권자가 따로 적혀 있어 시험에만 쓰고 시연에는 쓰지 않는다.

## 결과 (2026-12-20, 노트북 CPU)

| | 원곡 그대로 | 목소리만 (Demucs 후) |
|---|---|---|
| 전체 WER | 11.0% (49/446) | **2.7%** (12/446) |
| Twinkle | 2.1% | 0% |
| Jingle Bells | 5.2% | 2.3% |
| Mary | 21.3% | 4.5% |

- 반주를 빼면 오류가 크게 준다. 노래 파이프라인은 Demucs → Whisper 순서로 간다.
- 받아쓰기 시간은 곡당 38~50초, Demucs는 곡당 약 2.5분(CPU).
- 남은 오류는 소리가 비슷한 단어다: o'er→or, sleighing→slaying(뜻이 바뀜), lank→length. LLM 지시문에서 문맥으로 바로잡게 한다(`llm/prompt_poc`).
- 영상 앞 채널 인사말이 가사로 적힌다. 맨 앞 인사말과 아래의 지어낸 말을 빼면 1.6%.
- Mary 1:54의 "Thank you"는 소리가 없는 구간(-60 dB 이하)에서 Whisper가 지어낸 말이다(확신도 0.01, 길이 0.02초). → 확신도·길이·소리 크기로 걸러내는 필터가 필요하다.
- 단어 시간: 순서 뒤바뀜 0, 단어의 97~100%가 목소리 구간 안, 원곡과 목소리 결과의 같은 단어 시작 시간 차이 중앙값 0.02~0.06초(83~94%가 0.3초 이내).
