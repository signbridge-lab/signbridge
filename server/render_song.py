"""'작은 별'의 가사 줄마다 수어 영상을 만들어 서버의 동요 영상 폴더에 넣는다.

모션 워커, Redis, 렌더러를 먼저 켠 뒤 저장소 루트에서 실행한다. 주소는 sign_pipeline.py 참고.

    python -m server.render_song            # 6줄 모두
    python -m server.render_song --lines 3  # 3번째 줄만 다시
"""

import argparse
from time import monotonic

from server.paths import DATA_DIR
from server.routers.song_jobs import Song, line_video_path
from server.sign_pipeline import SignPipeline, SignPipelineError, gloss_message


def line_times_ms(song: Song, line_no: int) -> tuple[int, int]:
    """줄의 시작과 끝. 끝은 다음 줄이 시작할 때, 마지막 줄은 곡이 끝날 때다."""
    starts = [line.t for line in song.lines] + [song.duration]
    return starts[line_no - 1] * 1000, starts[line_no] * 1000


def seamless_start(ready: list[float], lengths: list[float]) -> float:
    """앞에서부터 이어 재생할 때 중간에 멈추지 않으려면 몇 초 뒤에 시작해야 하는지 계산한다."""
    return max(at - sum(lengths[:index]) for index, at in enumerate(ready))


def render(song: Song, line_numbers: list[int], pipeline: SignPipeline) -> bool:
    """줄마다 영상을 만들고 걸린 시간을 적는다. 실패한 줄은 건너뛰고 나머지를 계속 만든다."""
    started = monotonic()
    ready, lengths, failed = [], [], []
    for line_no in line_numbers:
        line = song.lines[line_no - 1]
        gloss = gloss_message(line.gloss, *line_times_ms(song, line_no))
        path = line_video_path(song.id, line_no)
        try:
            video = pipeline.make(gloss)
            pipeline.download(video.trace_id, path)
        except SignPipelineError as error:
            failed.append(line_no)
            print(f"{line_no}번째 줄 실패 - {error} (trace_id {gloss['trace_id']})")
            continue
        ready.append(monotonic() - started)
        lengths.append(video.video_seconds)
        print(
            f"{line_no}번째 줄 완성 - 모션 {video.motion_seconds:.2f}초, "
            f"렌더링 {video.render_seconds:.1f}초, 영상 {video.video_seconds:.1f}초 "
            f"→ {path} (trace_id {video.trace_id})"
        )

    if failed:
        print(
            f"{len(failed)}줄 실패: {', '.join(map(str, failed))}. --lines로 다시 실행"
        )
        return False
    print(f"{len(ready)}줄 완성. 첫 영상까지 {ready[0]:.1f}초, 전체 {ready[-1]:.1f}초")
    if len(ready) == len(song.lines):
        wait = seamless_start(ready, lengths)
        print(f"멈추지 않고 이어 보려면 시작하고 {wait:.1f}초 뒤부터 재생")
    return True


def main(argv: list[str] | None = None) -> int:
    song = Song.model_validate_json((DATA_DIR / "twinkle.json").read_bytes())
    count = len(song.lines)
    parser = argparse.ArgumentParser(description="동요 줄별 수어 영상 만들기")
    parser.add_argument(
        "--lines",
        type=int,
        nargs="+",
        choices=range(1, count + 1),
        default=list(range(1, count + 1)),
        metavar="줄",
        help=f"만들 줄 번호 (1-{count}). 없으면 모두",
    )
    args = parser.parse_args(argv)
    return 0 if render(song, args.lines, SignPipeline()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
