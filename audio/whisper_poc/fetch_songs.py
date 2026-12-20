"""시험용 동요 3곡의 소리만 받아 work/source/*.wav 로 저장한다.

연구용이다. 음원은 커밋하지 않고, 시험이 끝나면 work/ 폴더를 지운다.
"""
import subprocess
from pathlib import Path

import imageio_ffmpeg
import yt_dlp

FF = imageio_ffmpeg.get_ffmpeg_exe()
OUT = Path(__file__).resolve().parent / "work" / "source"
SONGS = {"1_twinkle": "xfAWGQe6bII", "2_jingle_bells": "bfHVStCs8UI", "3_mary": "9Mn9eHHHloA"}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, vid in SONGS.items():
        wav = OUT / f"{name}.wav"
        if wav.exists():
            continue
        opts = {"format": "bestaudio/best", "outtmpl": str(OUT / f"{name}.%(ext)s"), "noplaylist": True,
                "quiet": True, "noprogress": True, "ffmpeg_location": FF}
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(f"https://www.youtube.com/watch?v={vid}")
                src = Path(y.prepare_filename(info))
            subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(src), "-ar", "44100", "-ac", "2", str(wav)],
                           check=True)
            src.unlink()
            print("OK", name, info["duration"], "s")
        except (yt_dlp.utils.DownloadError, subprocess.CalledProcessError) as e:  # 한 곡이 막혀도 계속
            print("FAIL", name, str(e)[:300])


if __name__ == "__main__":
    main()
