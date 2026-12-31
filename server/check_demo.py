"""시연 전에 앱이 보여 줄 수어 영상을 서버에서 모두 받아 재생할 수 있는지 확인한다.

앱과 같은 주소를 부른다: GET /books → 쪽별 영상, GET /songs → 줄별 영상. 파일이 있는지만 보지 않고
끝까지 받아 보므로 영상 폴더 설정, 끊긴 파일, 휴대폰이 접속할 주소의 문제도 찾는다.

    python -m server.check_demo                                 # 이 컴퓨터의 서버
    python -m server.check_demo --server http://<서버 주소>:8000  # 휴대폰·독서대가 쓰는 주소
"""

import argparse
import json
from collections.abc import Callable, Iterator
from http.client import HTTPException
from time import monotonic
from urllib.request import urlopen

DEFAULT_SERVER_URL = "http://127.0.0.1:8000"
TIMEOUT_SECONDS = 30


def download(url: str) -> bytes:
    with urlopen(url, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def boxes(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """MP4를 이루는 상자(크기, 이름, 내용)를 차례로 꺼낸다."""
    start = 0
    while start < len(data):
        size, header = int.from_bytes(data[start : start + 4]), 8
        if size == 1:  # 4GB가 넘는 상자는 크기를 뒤에 따로 적는다
            size, header = int.from_bytes(data[start + 8 : start + 16]), 16
        elif size == 0:  # 파일 끝까지라는 뜻
            size = len(data) - start
        if size < header or start + size > len(data):
            raise ValueError("파일이 중간에 끊김")
        yield data[start + 4 : start + 8], data[start + header : start + size]
        start += size


def video_seconds(data: bytes) -> float:
    """영상 길이를 돌려준다. 앱에서 재생하지 못할 파일이면 이유를 담아 ValueError를 낸다."""
    if data[4:8] != b"ftyp":
        raise ValueError("MP4 파일이 아님")
    movie = dict(boxes(data)).get(b"moov", b"")
    header = dict(boxes(movie)).get(b"mvhd", b"")
    if not header:
        raise ValueError("재생 정보가 없음")
    if b"avc1" not in movie:
        raise ValueError("H.264 영상이 아님")
    # 판 1은 시각과 길이를 8바이트로 적는다.
    scale, length = (20, 8) if header[0] == 1 else (12, 4)
    ticks = int.from_bytes(header[scale : scale + 4])
    duration = int.from_bytes(header[scale + 4 : scale + 4 + length])
    if not ticks or not duration:
        raise ValueError("영상 길이가 0초")
    return duration / ticks


def check_videos(
    name: str, unit: str, urls: list[str | None], get: Callable[[str], bytes]
) -> list[int]:
    """영상을 하나씩 받아 확인하고, 고쳐야 할 번호를 돌려준다. 번호는 1부터 센다."""
    started = monotonic()
    seconds, problems = 0.0, {}
    for number, url in enumerate(urls, start=1):
        if url is None:
            problems[number] = "영상 없음"
            continue
        try:
            seconds += video_seconds(get(url))
        except (OSError, HTTPException) as error:
            problems[number] = f"받지 못함 ({error})"
        except ValueError as error:
            problems[number] = str(error)
    print(
        f"{name}: {len(urls)}{unit} 중 {len(urls) - len(problems)}{unit} 준비됨 "
        f"(영상 {seconds:.0f}초, 받는 데 {monotonic() - started:.1f}초)"
    )
    for number, reason in problems.items():
        print(f"  - {number}{unit}: {reason}")
    return list(problems)


def check(server: str, get: Callable[[str], bytes] = download) -> bool:
    """책과 동요의 영상을 모두 확인한다. 고칠 것이 있으면 다시 만드는 명령을 적는다."""
    server = server.rstrip("/")
    commands = []
    for book in json.loads(get(f"{server}/books")):
        pages = json.loads(get(f"{server}/books/{book['id']}/pages"))
        urls = [page["videoUrl"] for page in pages]
        if numbers := check_videos(book["titleKo"], "쪽", urls, get):
            commands.append(f"server.render_book --pages {' '.join(map(str, numbers))}")
    for song in json.loads(get(f"{server}/songs")):
        urls = [line["videoUrl"] for line in song["lines"]]
        if numbers := check_videos(song["titleKo"], "줄", urls, get):
            commands.append(f"server.render_song --lines {' '.join(map(str, numbers))}")

    print("시연할 영상이 모두 준비됨" if not commands else "다시 만들 영상이 있음:")
    for command in commands:
        print(f"  python -m {command}")
    return not commands


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="시연할 수어 영상 점검")
    parser.add_argument(
        "--server",
        default=DEFAULT_SERVER_URL,
        metavar="주소",
        help=f"서버 주소. 없으면 {DEFAULT_SERVER_URL}",
    )
    server = parser.parse_args(argv).server
    try:
        return 0 if check(server) else 1
    except (OSError, HTTPException, ValueError) as error:
        print(f"{server}에서 책·동요 목록을 받지 못함: {error}")
        print("서버가 켜져 있는지, 주소와 포트가 맞는지, 방화벽이 막지 않는지 확인")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
