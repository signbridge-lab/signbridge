# audio/ — 오디오

- 담당: 박은서
- 하는 일: 유튜브 동요·오디오 파일 입력(Demucs 보컬 분리 → Whisper), 자막 파서(SRT/VTT)
- 지침: [docs/guides/02-audio-llm.md](../docs/guides/02-audio-llm.md)
- 규칙: 원본 음원은 커밋하지 않는다. 처리 후 바로 삭제.

- [whisper_poc/](whisper_poc/README.md): 동요 받아쓰기 PoC (yt-dlp → Demucs → faster-whisper, 정답 가사와 WER 비교)
