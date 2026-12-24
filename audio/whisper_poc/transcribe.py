"""무료 로컬 Whisper(faster-whisper)로 원곡과 목소리만 남긴 소리를 받아 적는다.

입력: work/source/<곡>.wav, work/separated/htdemucs/<곡>/vocals.wav
출력: work/transcripts/<곡>_<original|vocals>_<모델>.json (문장 구간과 단어별 시작·끝·확신도)
사용: python transcribe.py [모델 이름, 기본 small]
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from faster_whisper import WhisperModel

WORK = Path(__file__).resolve().parent / "work"
SONGS = ("1_twinkle", "2_jingle_bells", "3_mary")


def load(wav, sr=16000):
    """ffmpeg로 16 kHz 모노 float32 배열을 만든다 (PyAV 버전 문제를 피하려고 직접 디코딩)."""
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav),
                          "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def main(name="small"):
    out = WORK / "transcripts"
    out.mkdir(parents=True, exist_ok=True)
    model = WhisperModel(name, device="cpu", compute_type="int8")
    for song in SONGS:
        for kind, wav in (("original", WORK / "source" / f"{song}.wav"),
                          ("vocals", WORK / "separated" / "htdemucs" / song / "vocals.wav")):
            t = time.time()
            segs, info = model.transcribe(load(wav), language="en", word_timestamps=True, beam_size=5)
            segs = [{"start": s.start, "end": s.end, "text": s.text,
                     "words": [[w.word, round(w.start, 2), round(w.end, 2), round(w.probability, 2)] for w in s.words]}
                    for s in segs]
            sec = time.time() - t
            (out / f"{song}_{kind}_{name}.json").write_text(
                json.dumps({"seconds": sec, "audio": info.duration, "segments": segs}, ensure_ascii=False, indent=1),
                encoding="utf-8")
            print(song, kind, f"{sec:.0f}s", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:2])
