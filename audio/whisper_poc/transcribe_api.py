"""Whisper API(유료, OpenAI whisper-1)로 같은 소리를 받아 적어 무료 로컬 버전과 비교한다.

- 키는 저장소 루트 .env 의 WHISPER_API_KEY 에서 읽는다(값을 출력하지 않는다).
- 보내기 전에 16 kHz 모노 mp3로 줄인다(API 파일 크기 제한 25 MB, 업로드 시간 절약).
- 결과는 transcribe.py 와 같은 형식으로 work/transcripts/<곡>_<original|vocals>_whisper-1.json 에 저장한다.
  이미 있는 파일은 다시 보내지 않는다(돈을 두 번 쓰지 않게).
사용: python transcribe_api.py [--dry-run]   # --dry-run 은 길이와 예상 비용만 보여 준다
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
REPO = HERE.parents[1]
MODEL = "whisper-1"
USD_PER_MIN = 0.006  # 2026-12 기준 추정치. 실행 전에 OpenAI 가격 페이지에서 확인
SONGS = ("1_twinkle", "2_jingle_bells", "3_mary")


def load_key():
    for line in (REPO / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("WHISPER_API_KEY="):
            key = line.split("=", 1)[1].strip().strip('"')
            if key:
                return key
    sys.exit(".env 에 WHISPER_API_KEY 가 비어 있어요.")


def duration(wav):
    out = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(wav)], check=False, capture_output=True, text=True).stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def to_mp3(wav, song, kind):
    mp3 = WORK / "upload" / f"{song}_{kind}.mp3"
    mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "16000",
                    "-b:a", "48k", str(mp3)], check=True)
    return mp3


def jobs():
    for song in SONGS:
        yield song, "original", WORK / "source" / f"{song}.wav"
        yield song, "vocals", WORK / "separated" / "htdemucs" / song / "vocals.wav"


def main():
    dry = "--dry-run" in sys.argv
    todo = [(s, k, w) for s, k, w in jobs() if not (WORK / "transcripts" / f"{s}_{k}_{MODEL}.json").exists()]
    minutes = sum(duration(w) for _, _, w in todo) / 60
    print(f"보낼 파일 {len(todo)}개, 합계 {minutes:.1f}분, 예상 비용 약 ${minutes * USD_PER_MIN:.3f} ({MODEL})")
    if dry or not todo:
        return
    import openai

    client = openai.OpenAI(api_key=load_key())
    for song, kind, wav in todo:
        t = time.time()
        try:
            with to_mp3(wav, song, kind).open("rb") as f:
                r = client.audio.transcriptions.create(model=MODEL, file=f, language="en",
                                                       response_format="verbose_json",
                                                       timestamp_granularities=["word", "segment"])
        except openai.AuthenticationError:
            sys.exit("인증 실패: WHISPER_API_KEY 를 확인하세요.")
        except openai.RateLimitError as e:
            sys.exit(f"요청이 거절됐어요(429). 크레딧이 없거나 한도에 닿았을 수 있어요: {e.message}")
        except openai.PermissionDeniedError as e:
            sys.exit(f"권한 없음(키의 Audio 권한을 확인하세요): {e.message}")
        except openai.APIStatusError as e:
            sys.exit(f"API 오류 {e.status_code}: {e.message}")
        except openai.APIConnectionError:
            sys.exit("네트워크 오류예요.")
        words = [[w.word, round(w.start, 2), round(w.end, 2), None] for w in (r.words or [])]
        segs = [{"start": s.start, "end": s.end, "text": s.text,
                 "words": [w for w in words if s.start <= w[1] < s.end]} for s in (r.segments or [])]
        sec = time.time() - t
        (WORK / "transcripts" / f"{song}_{kind}_{MODEL}.json").write_text(
            json.dumps({"seconds": sec, "audio": r.duration, "segments": segs}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(song, kind, f"{sec:.0f}s", flush=True)


if __name__ == "__main__":
    main()
