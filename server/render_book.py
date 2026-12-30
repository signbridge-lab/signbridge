"""피노키오의 쪽마다 수어 영상을 만들어 서버의 동화 영상 폴더에 넣는다.

한 쪽에는 문장이 여러 개다. 부정·질문 표정이 옆 문장까지 번지지 않게 문장마다 영상을 만든 뒤
하나로 잇는다. ffmpeg가 필요하다. 모션 워커, Redis, 렌더러를 먼저 켠 뒤 저장소 루트에서
실행한다. 주소는 sign_pipeline.py 참고.

    python -m server.render_book               # 18쪽 모두
    python -m server.render_book --pages 4 10  # 4쪽과 10쪽만 다시
"""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from server.paths import DATA_DIR
from server.routers.books import Book, BookPage, load_book, page_video_path
from server.sign_pipeline import SignPipeline, SignPipelineError, gloss_message


def join_videos(parts: list[Path], path: Path) -> None:
    """문장 영상을 순서대로 잇는다. 같은 렌더러가 만든 같은 형식이라 다시 압축하지 않는다."""
    names = parts[0].with_name("parts.txt")
    names.write_text("".join(f"file '{part.name}'\n" for part in parts))
    path.parent.mkdir(parents=True, exist_ok=True)
    joined = path.with_suffix(".part")
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(names)]
    command += ["-c", "copy", "-movflags", "+faststart", "-f", "mp4", str(joined)]
    try:
        done = subprocess.run(command, capture_output=True, check=False)
        if done.returncode:
            reason = done.stderr.decode(errors="replace").strip()[-300:]
            raise SignPipelineError("영상 잇기", reason)
        os.replace(joined, path)
    except OSError as error:
        raise SignPipelineError("영상 잇기", str(error)) from error
    finally:
        joined.unlink(missing_ok=True)


def render_page(page: BookPage, path: Path, pipeline: SignPipeline) -> str:
    """쪽 하나를 만들고 걸린 시간을 돌려준다. 한 문장이라도 실패하면 쪽 영상을 바꾸지 않는다."""
    motion = render = length = 0.0
    with TemporaryDirectory() as folder:
        parts = []
        for number, sentence in enumerate(page.sentences, start=1):
            gloss = gloss_message(sentence.gloss, sentence_type=sentence.type)
            part = Path(folder) / f"{number}.mp4"
            try:
                video = pipeline.make(gloss)
                pipeline.download(video.trace_id, part)
            except SignPipelineError as error:
                reason = (
                    f"{error.reason} ({number}번째 문장, trace_id {gloss['trace_id']})"
                )
                raise SignPipelineError(error.stage, reason) from error
            parts.append(part)
            motion += video.motion_seconds
            render += video.render_seconds
            length += video.video_seconds
        join_videos(parts, path)
    return (
        f"문장 {len(parts)}개, 모션 {motion:.2f}초, 렌더링 {render:.1f}초, "
        f"영상 {length:.1f}초"
    )


def render(book: Book, pages: list[BookPage], pipeline: SignPipeline) -> bool:
    """쪽마다 영상을 만든다. 실패한 쪽은 건너뛰고 나머지를 계속 만든다."""
    started = monotonic()
    failed = []
    for page in pages:
        path = page_video_path(book.id, page.pageNo)
        try:
            times = render_page(page, path, pipeline)
        except SignPipelineError as error:
            failed.append(page.pageNo)
            print(f"{page.pageNo}쪽 실패 - {error}")
            continue
        print(f"{page.pageNo}쪽 완성 - {times} → {path}")

    print(
        f"{len(pages) - len(failed)}쪽 완성, 전체 {monotonic() - started:.1f}초"
        + (f". 실패한 쪽: {' '.join(map(str, failed))}" if failed else "")
    )
    return not failed


def main(argv: list[str] | None = None) -> int:
    book, pages = load_book(DATA_DIR / "pinocchio.json")
    parser = argparse.ArgumentParser(description="동화 쪽별 수어 영상 만들기")
    parser.add_argument(
        "--pages",
        type=int,
        nargs="+",
        choices=range(1, len(pages) + 1),
        default=list(range(1, len(pages) + 1)),
        metavar="쪽",
        help=f"만들 쪽 번호 (1-{len(pages)}). 없으면 모두",
    )
    args = parser.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        parser.error("ffmpeg가 필요함. 설치한 뒤 다시 실행")
    chosen = [page for page in pages if page.pageNo in args.pages]
    return 0 if render(book, chosen, SignPipeline()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
