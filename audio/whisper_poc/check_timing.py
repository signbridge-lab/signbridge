"""단어별 시간(타임스탬프) 점검.

- 순서가 뒤바뀐 단어, 너무 짧거나 긴 단어
- 단어가 실제로 목소리가 나는 구간 안에 있는지 (-35 dB 기준)
- 원곡과 목소리 결과에서 같은 단어의 시작 시간 차이
사용: python check_timing.py [모델 이름, 기본 small]
사람이 귀로 확인할 수 있게 work/timing/<곡>_<모델>_beep.wav (단어 시작마다 짧은 삑)와 <곡>_<모델>_words.txt 를 만든다.
"""
import difflib
import json
import re
import statistics as st
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf

WORK = Path(__file__).resolve().parent / "work"
SR = 16000
SONGS = ("1_twinkle", "2_jingle_bells", "3_mary")


def load(wav):
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def words(song, kind, name):
    d = json.loads((WORK / "transcripts" / f"{song}_{kind}_{name}.json").read_text(encoding="utf-8"))
    out = []
    for s in d["segments"]:
        for w, a, b, p in s["words"]:
            t = re.sub(r"[^a-z0-9]", "", w.lower())
            if t:
                out.append((t, a, b, p))
    return out


def main(name="small"):
    (WORK / "timing").mkdir(parents=True, exist_ok=True)
    for song in SONGS:
        print(f"\n### {song}")
        voc = load(WORK / "separated" / "htdemucs" / song / "vocals.wav")
        fr = int(0.05 * SR)
        rms = np.sqrt(np.convolve(voc ** 2, np.ones(fr) / fr, mode="same") + 1e-12)
        loud = 20 * np.log10(rms / rms.max()) > -35  # 목소리가 나는 곳
        found = {}
        for kind in ("original", "vocals"):
            ws = found[kind] = words(song, kind, name)
            dur = [b - a for _, a, b, _ in ws]
            back = sum(1 for i in range(1, len(ws)) if ws[i][1] < ws[i - 1][1] - 0.01)
            inside = [loud[max(0, int(a * SR)):max(int(a * SR) + 1, int(b * SR))].mean() > 0.3 for _, a, b, _ in ws]
            print(f"{kind}: 단어 {len(ws)} | 길이 중앙값 {st.median(dur):.2f}s | 0.05s 미만 {sum(d < 0.05 for d in dur)}"
                  f" | 순서 뒤바뀜 {back} | 목소리 구간 안 {sum(inside) / len(ws):.0%}")
        a, b = found["original"], found["vocals"]
        sm = difflib.SequenceMatcher(None, [x[0] for x in a], [x[0] for x in b], autojunk=False)
        diffs = [abs(a[i + k][1] - b[j + k][1]) for i, j, n in sm.get_matching_blocks() for k in range(n)]
        if diffs:
            print(f"원곡↔목소리 같은 단어 {len(diffs)}개 시작 시간 차이: 중앙값 {st.median(diffs):.2f}s,"
                  f" 0.3s 이내 {sum(d <= 0.3 for d in diffs) / len(diffs):.0%}")
        out = voc.copy() * 0.8
        t = np.arange(int(0.06 * SR)) / SR
        beep = 0.25 * np.sin(2 * np.pi * 1500 * t) * np.hanning(len(t))
        for _, s, _, _ in b:
            i = int(s * SR)
            out[i:i + len(beep)] += beep[:len(out[i:i + len(beep)])]
        sf.write(WORK / "timing" / f"{song}_{name}_beep.wav", np.clip(out, -1, 1), SR)
        (WORK / "timing" / f"{song}_{name}_words.txt").write_text(
            "\n".join(f"{int(s // 60)}:{s % 60:05.2f}  {w}" for w, s, _, _ in b), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:2])
