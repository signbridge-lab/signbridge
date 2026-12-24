"""어휘 단어의 WLASL 영상 링크가 지금도 열리는지 확인한다 (영상은 받지 않는다).

WLASL 준비 1단계. WLASL_v0.3.json은 WLASL 저장소(github.com/dxli94/WLASL)에서 받아
<data>/wlasl/ 에 둔다. 결과 CSV를 download_wlasl.py와 clip_wlasl_youtube.py가 읽는다.

- 유튜브: oEmbed 주소로 영상이 공개 상태인지만 묻는다.
- 그 밖의 사이트: HEAD 요청(안 되면 첫 1바이트만 GET)으로 응답 코드만 본다.

사용법 (레포 루트에서):
    python motion/data/check_wlasl_links.py C:/signbridge-data/wlasl/WLASL_v0.3.json \
        --out C:/signbridge-data/wlasl/link_check_100.csv

결과: 영상마다 alive / dead / unknown(차단·시간 초과 등). WLASL의 빠진 영상은
저자에게 요청할 수 있다(WLASL README "Requesting Missing / Pre-processed Videos").
"""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VOCAB = ROOT / "llm" / "vocab" / "vocab_100.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; signbridge-linkcheck)"}
TIMEOUT = 15


def vocab_names(path: Path, wlasl_glosses: set[str]) -> dict[str, str]:
    """WLASL 단어 이름 → 우리 글로스. 글로스마다 첫 번째로 맞는 이름 하나만 쓴다."""
    names: dict[str, str] = {}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            gloss = row["gloss"].lower()
            forms = [gloss, gloss.replace("-", " ")]
            forms += [
                x.strip().lower() for x in row["english_forms"].split(";") if x.strip()
            ]
            match = next((n for n in forms if n in wlasl_glosses), None)
            if match:
                names[match] = row["gloss"]
    return names


def request_status(url: str, method: str) -> int:
    req = urllib.request.Request(url, method=method, headers=HEADERS)
    if method == "GET":
        req.add_header("Range", "bytes=0-0")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


VIDEO_MARKERS = (b"ftyp", b"moov", b"mdat", b"wide", b"free")  # MP4/MOV 상자 이름
WEBM_MAGIC = b"\x1a\x45\xdf\xa3"


def looks_like_video(head: bytes) -> bool:
    """파일 앞부분으로 MP4/MOV/WebM 영상인지 본다."""
    return head.startswith(WEBM_MAGIC) or any(m in head[:16] for m in VIDEO_MARKERS)


def check(url: str) -> str:
    try:
        if "youtu" in url:
            oembed = (
                "https://www.youtube.com/oembed?format=json&url="
                + urllib.parse.quote(url, safe="")
            )
            code = request_status(oembed, "GET")
            return (
                "alive"
                if code == 200
                else "dead"
                if code in (400, 401, 403, 404)
                else "unknown"
            )
        # 응답 코드만 보면 안 된다: 어떤 사이트(aslsearch)는 200과 함께 작은 HTML 페이지를 준다.
        # 앞부분 64바이트를 받아 실제 영상 파일인지 확인한다.
        req = urllib.request.Request(url, headers={**HEADERS, "Range": "bytes=0-63"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                head = resp.read(64)
        except urllib.error.HTTPError as e:
            return "dead" if e.code in (404, 410) else "unknown"
        return "alive" if looks_like_video(head) else "dead"
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
    ):  # 연결 실패, 시간 초과, 인증서 오류 등
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wlasl_json", type=Path)
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCAB)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=16)
    args = parser.parse_args(argv)

    wlasl = json.loads(args.wlasl_json.read_text("utf-8"))
    names = vocab_names(args.vocab, {e["gloss"].lower() for e in wlasl})
    items = []
    for entry in wlasl:
        gloss = names.get(entry["gloss"].lower())
        if gloss:
            for inst in entry["instances"]:
                items.append((gloss, inst))

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        statuses = list(pool.map(lambda it: check(it[1]["url"]), items))

    per_gloss: dict[str, Counter] = defaultdict(Counter)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["gloss", "video_id", "signer_id", "source", "split", "url", "status"]
        )
        for (gloss, inst), status in zip(items, statuses):
            per_gloss[gloss][status] += 1
            writer.writerow(
                [
                    gloss,
                    inst["video_id"],
                    inst["signer_id"],
                    inst["source"],
                    inst["split"],
                    inst["url"],
                    status,
                ]
            )

    total = Counter(statuses)
    n = len(statuses)
    print(
        f"영상 {n}개: alive {total['alive']} / dead {total['dead']} / unknown {total['unknown']}"
    )
    print(f"살아 있는 비율: {100 * total['alive'] / n:.1f}%")
    by_source: dict[str, Counter] = defaultdict(Counter)
    for (_, inst), status in zip(items, statuses):
        by_source[inst["source"]][status] += 1
    for source, c in sorted(by_source.items(), key=lambda kv: -sum(kv[1].values())):
        print(
            f"  {source}: alive {c['alive']} / dead {c['dead']} / unknown {c['unknown']}"
        )
    low = sorted((c["alive"], g) for g, c in per_gloss.items() if c["alive"] < 5)
    if low:
        print("살아 있는 영상 5개 미만: " + ", ".join(f"{g}({a})" for a, g in low))
    print(f"저장: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
