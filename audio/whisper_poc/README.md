# 동요 받아쓰기 PoC (SB-17, WBS 2.2.1·2.2.2)

유튜브 동요 → 소리만 받기(yt-dlp) → 반주 빼기(Demucs) → 받아쓰기(Whisper) 흐름을 노트북에서 시험한다.
Whisper는 무료 로컬 버전(faster-whisper `small`, CPU, int8)과 Whisper API(`whisper-1`)를 비교했다.

## 실행

```bash
pip install -r audio/whisper_poc/requirements.txt
cd audio/whisper_poc
python fetch_songs.py                                   # work/source/*.wav
python -m demucs -n htdemucs -o work/separated work/source/*.wav
python transcribe.py small                              # work/transcripts/*.json
python score.py small                                   # 정답 가사와 비교 (WER)
python check_timing.py small                            # 단어 시간 점검, 확인용 삑 소리 파일
python transcribe_api.py --dry-run                      # Whisper API: 길이와 예상 비용만
python transcribe_api.py                                # Whisper API로 받아쓰기 (.env 의 WHISPER_API_KEY)
python score.py whisper-1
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
- 받아쓰기 시간은 곡당 38~50초. Demucs 시간과 메모리는 아래 "Demucs 시간과 메모리"에 적었다.
- 남은 오류는 소리가 비슷한 단어다: o'er→or, sleighing→slaying(뜻이 바뀜), lank→length. LLM 지시문에서 문맥으로 바로잡게 한다(`llm/prompt_poc`).
- 영상 앞 채널 인사말이 가사로 적힌다. 맨 앞 인사말과 아래의 지어낸 말을 빼면 1.6%.
- Mary 1:54의 "Thank you"는 소리가 없는 구간(-60 dB 이하)에서 Whisper가 지어낸 말이다(확신도 0.01, 길이 0.02초). → 확신도·길이·소리 크기로 걸러내는 필터가 필요하다.
- 단어 시간: 순서 뒤바뀜 0, 단어의 97~100%가 목소리 구간 안, 원곡과 목소리 결과의 같은 단어 시작 시간 차이 중앙값 0.02~0.06초(83~94%가 0.3초 이내).

## Demucs 시간과 메모리 (2027-01-01, 노트북 CPU)

위의 3곡을 `htdemucs`로 한 곡씩 분리하며 쟀다. 노트북은 i5-1340P, 메모리 32GB이고 GPU는 쓰지 않았다.

| 곡 | 길이 | 분리 시간 | 길이 대비 | 최대 메모리 (확보 / 실제 사용) |
|---|---|---|---|---|
| Jingle Bells | 84.7초 | 149.5초 | 1.76배 | 2.44GB / 1.21GB |
| Mary | 114.9초 | 196.7초 | 1.71배 | 2.51GB / 1.25GB |
| Twinkle (3번 잰 가운데 값) | 138.1초 | 235.5초 | 1.71배 | 2.59GB / 1.39GB |
| Jingle Bells (논리 CPU 2개로 제한) | 84.7초 | 138.4초 | 1.63배 | 1.91GB / 1.19GB |

- 분리 시간은 모델을 불러오고 결과를 저장하는 시간까지 포함한다.
- Twinkle은 분리에만 약 4분이 걸려 재생 시작 지연 목표(60초)를 넘는다. 시연 곡은 미리 처리해 두는 것을 제안한다. 새 노래를 빨리 처리하는 방법은 1/22 이후에 비교한다.
- 메모리는 AWS `t3.large`(8GB)보다 작다. 서버에서 함께 도는 프로그램의 메모리는 따로 확인해야 한다.
- Twinkle은 3번 쟀고 결과가 거의 같았다(231.6초, 235.5초, 235.6초. 메모리 2.59~2.61GB). 나머지는 한 번만 쟀다.
- CPU를 줄였을 때 더 빠르게 나온 것은 우연한 차이일 수 있다.
- AWS에서는 재지 않았다. CPU가 달라 시간이 다를 수 있다.

## 무료 로컬 vs Whisper API (2026-12-20)

`transcribe_api.py`로 같은 6개 파일을 OpenAI `whisper-1`에 보냈다(16 kHz 모노 mp3로 줄여서). 키는 `.env`의 `WHISPER_API_KEY`.

| | 로컬 small (무료) | Whisper API (`whisper-1`) |
|---|---|---|
| 원곡 그대로 WER | 11.0% | 2.7% |
| **목소리만 WER** | 2.7% | **0.9%** (4/446) |
| 곡당 시간 | 38~50초 (노트북 CPU) | 4~8초 |
| 비용 | 0 | 11.3분에 약 $0.07 (분당 약 $0.006, 추정) |
| 단어 확신도 | 있음 | 없음 |
| 0.05초 미만 단어 (목소리) | 0~2개 | 12~19개 |

- API는 로컬이 틀린 o'er, sleighing, lank를 모두 맞게 적었다. 남은 오류는 "hey" 하나 더 적음, bobtail→bob tail, and→as.
- API도 원곡에서는 노래가 끝난 뒤 없는 가사를 지어냈다(Twinkle 137.6초 "How I wonder what you are", 0.4초). 목소리만 넣은 결과에는 없었다.
- API는 단어 확신도를 주지 않아서, 지어낸 말은 길이·소리 크기로만 걸러야 한다. 단어 경계도 로컬보다 덜 정밀하다(아주 짧은 단어가 많음). 문장 구간 시간은 로컬과 거의 같다.
- 제안: **Demucs → Whisper API**를 기본으로 하고, 키가 없거나 한도에 닿으면 로컬 small로 대신한다. 기본값은 팀 결정(TEAM DECISION NEEDED).
