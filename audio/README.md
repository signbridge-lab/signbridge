# audio/ — 오디오

- 담당: 박은서
- 하는 일: 유튜브 동요·오디오 파일 입력(Demucs 보컬 분리 → Whisper), 자막 파서(SRT/VTT)
- 지침: [docs/guides/02-audio-llm.md](../docs/guides/02-audio-llm.md)
- 규칙: 원본 음원은 커밋하지 않는다. 처리 후 바로 삭제.

- [whisper_poc/](whisper_poc/README.md): 동요 받아쓰기 PoC (yt-dlp → Demucs → faster-whisper, 정답 가사와 WER 비교)
- `subtitle_parser.py`: 자막 파일(SRT·VTT)을 문장 단위 텍스트로 만든다 (아래 설명)

## 자막 파서

자막은 화면 시간에 맞춰 글이 토막 나 있다. 이어서 온전한 문장으로 만들고 문장마다 시작·끝 시각(ms)을 붙인다.

```bash
python -m audio.subtitle_parser 자막파일.srt   # 한 줄에 문장 하나 (JSON)
python -m pytest audio/tests
```

코드에서는 `parse_subtitle(파일 내용 bytes)`를 부른다. 읽을 수 없는 파일이면 `ValueError`가 난다.

```json
{"text": "The girl had a small cat.", "start_ms": 1000, "end_ms": 4000}
```

`input.raw`의 `text_segment`와 같은 모양이다. `msg_id`·`trace_id` 같은 봉투는 아직 붙이지 않는다. 서버에 연결할 때 붙인다.

문장을 나누는 규칙

- 마침표·물음표·느낌표에서 나눈다. `Mr.`이나 이름 머리글자(`J.`), 소문자로 이어지는 곳(`"Help!" he cried.`)은 나누지 않는다.
- 문장 부호 없이 3초 이상 쉬거나 말하는 사람이 바뀌면(줄 앞 `-`, `NARRATOR:`) 나눈다.
- 가사처럼 파일 전체에 `.` `!` `?`가 없으면 자막 한 칸을 한 문장으로 본다.
- 한 문장이 30단어나 20초를 넘으면 문장 부호가 드문 가사로 보고 그 부분만 자막 칸마다 나눈다.
- 문장이 칸 중간에서 끝나면 그 시각은 글자 수로 나눈 어림값이다.
- 말이 아닌 표시(`[door slams]`, 칸 전체가 `(laughing)`, `♪`)와 꾸밈 태그는 뺀다. `...`처럼 글자가 없는 문장도 뺀다.

아직 못 하는 것

- 유튜브 자동 자막처럼 앞 칸의 글이 다음 칸에 되풀이되는 파일은 같은 글이 겹쳐 나온다.
- 문장 부호가 드문 가사라도 30단어와 20초를 넘지 않는 부분은 여러 줄이 한 문장으로 남는다.
- 30단어나 20초를 넘는 이야기 문장은 문장 중간의 칸 경계에서 나뉜다.
