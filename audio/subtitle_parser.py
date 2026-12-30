"""자막 파일(SRT·VTT)을 읽어 문장 단위 텍스트로 만든다.

사용법 (레포 루트에서):
    python -m audio.subtitle_parser 자막파일.srt

하는 일
1. read_cues: 자막 칸(cue)마다 시작·끝 시각과 글을 읽는다
2. to_sentences: 여러 칸에 걸친 문장은 합치고, 한 칸에 든 여러 문장은 나눈다

문장 하나는 shared/schemas의 input.raw text_segment와 같은 모양이다
({"text", "start_ms", "end_ms"}). msg_id·trace_id 같은 봉투는 서버에 연결할 때 붙인다.

표준 라이브러리만 쓴다. API를 부르지 않는다 (비용 0).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# 문장 부호가 없어도 이보다 오래 쉬면 다른 문장으로 본다
MAX_GAP_MS = 3000
# 한 문장이 이보다 길면 문장 부호가 드문 가사로 보고 자막 칸마다 나눈다
MAX_SENTENCE_WORDS = 30
MAX_SENTENCE_MS = 20_000

_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
TIME_LINE = re.compile(rf"^\s*{_TIME}\s*-->\s*{_TIME}(?:\s|$)")
TAG = re.compile(r"</?[A-Za-z0-9][^<>]*>|\{\\[^{}]*\}")  # <i>, <00:01.000>, {\an8}
SOUND = re.compile(r"\[[^\[\]]*\]")  # [door slams]
WHOLE_PAREN = re.compile(r"\([^()]*\)")  # 칸 전체가 (laughing)
MUSIC = re.compile(r"[♩♪♫♬]")
SPEAKER = re.compile(r"^[A-Z][A-Z .']+:(?:\s+|$)")  # NARRATOR:
DASH = re.compile(r"^[-–—]\s*(?=\S)")  # 두 사람이 말할 때 줄 앞의 -

CLOSERS = "\"'”’)]"
OPENERS = "\"'“‘(["
ENDING = re.compile(rf"[.!?…]+[{re.escape(CLOSERS)}]*$")
ABBREVIATIONS = {"mr.", "mrs.", "ms.", "dr.", "st.", "prof.", "jr.", "sr."}


@dataclass(frozen=True)
class Cue:
    """자막 한 칸. lines는 화면에 나온 줄."""

    start_ms: int
    end_ms: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class _Word:
    text: str
    start_ms: int
    end_ms: int
    new_speaker: bool  # 줄 앞의 - 로 말하는 사람이 바뀜
    new_cue: bool


def decode(data: bytes) -> str:
    """자막 파일의 글자를 읽는다. UTF-8이 아니면 UTF-16, Windows 서유럽 글자 순서로 본다."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _to_ms(hour: str | None, minute: str, second: str, fraction: str) -> int:
    total = int(hour or 0) * 3600 + int(minute) * 60 + int(second)
    return total * 1000 + int(fraction.ljust(3, "0"))


def _clean_lines(lines: list[str]) -> tuple[str, ...]:
    """꾸밈 태그와 말이 아닌 표시([door slams], ♪)를 뺀다."""
    text = MUSIC.sub(" ", SOUND.sub(" ", TAG.sub("", "\n".join(lines))))
    text = html.unescape(text)
    if WHOLE_PAREN.fullmatch(text.strip()):
        return ()
    cleaned = (" ".join(line.split()) for line in text.split("\n"))
    return tuple(line for line in cleaned if line)


def read_cues(text: str) -> list[Cue]:
    """SRT·VTT 글에서 자막 칸을 시간 순서로 읽는다.

    두 형식 모두 "시작 --> 끝" 줄 다음에 글이 오므로 같은 방법으로 읽는다.
    번호, WEBVTT 머리말, NOTE·STYLE 묶음은 시간 줄 뒤에 있지 않아 저절로 빠진다.
    """
    raw: list[tuple[int, int, list[str]]] = []
    is_open = False
    for line in text.splitlines():
        match = TIME_LINE.match(line)
        if match:
            # 칸 사이에 빈 줄이 없으면 다음 칸 번호가 앞 칸 글에 붙으므로 뺀다
            if is_open and raw[-1][2] and raw[-1][2][-1].strip().isdigit():
                raw[-1][2].pop()
            parts = match.groups()
            start, end = _to_ms(*parts[:4]), _to_ms(*parts[4:])
            if start > end:
                raise ValueError(f"자막 시작이 끝보다 늦습니다: {line.strip()}")
            raw.append((start, end, []))
            is_open = True
        elif not line.strip():
            is_open = False
        elif is_open:
            raw[-1][2].append(line)

    if not raw:
        raise ValueError("자막을 찾지 못했습니다. SRT 또는 VTT 파일인지 확인하세요")
    cues = [Cue(start, end, _clean_lines(lines)) for start, end, lines in raw]
    return sorted((cue for cue in cues if cue.lines), key=lambda cue: cue.start_ms)


def _words(cue: Cue) -> list[_Word]:
    """칸의 시간을 글자 수에 비례해 단어마다 나눈다 (문장이 칸 중간에서 끝날 때 씀)."""
    found: list[tuple[str, bool]] = []
    for line in cue.lines:
        body = DASH.sub("", line)
        new_speaker = body != line
        without_name = SPEAKER.sub("", body)
        new_speaker = new_speaker or without_name != body
        for i, word in enumerate(without_name.split()):
            found.append((word, new_speaker and i == 0))

    total = sum(len(word) for word, _ in found)
    length = cue.end_ms - cue.start_ms
    words, done = [], 0
    for i, (word, new_speaker) in enumerate(found):
        start = cue.start_ms + round(length * done / total)
        done += len(word)
        end = cue.start_ms + round(length * done / total)
        words.append(_Word(word, start, end, new_speaker, i == 0))
    return words


def _ends_sentence(word: str, following: str) -> bool:
    if not ENDING.search(word):
        return False
    bare = word.strip(OPENERS + CLOSERS)
    if bare.lower() in ABBREVIATIONS:
        return False
    # J. M. Barrie 같은 이름 머리글자. 대명사 I는 이름으로 보지 않는다
    if re.fullmatch(r"[A-HJ-Z]\.", bare):
        return False
    # "Help!" he cried. 처럼 소문자로 이어지면 같은 문장이다
    return not following.lstrip(OPENERS)[:1].islower()


def _split_long(group: list[_Word]) -> list[list[_Word]]:
    """너무 긴 문장을 자막 칸마다 나눈다. 길지 않거나 한 칸에 든 문장은 그대로 둔다."""
    length = group[-1].end_ms - group[0].start_ms
    if len(group) <= MAX_SENTENCE_WORDS and length <= MAX_SENTENCE_MS:
        return [group]
    parts: list[list[_Word]] = []
    for word in group:
        if word.new_cue or not parts:
            parts.append([])
        parts[-1].append(word)
    return parts


def to_sentences(cues: list[Cue], max_gap_ms: int = MAX_GAP_MS) -> list[dict]:
    """자막 칸을 문장 단위로 묶거나 나눈다."""
    words = [word for cue in cues for word in _words(cue)]
    # 노래 가사처럼 문장 부호가 하나도 없으면 칸 하나를 문장 하나로 본다
    has_ending = any(ENDING.search(word.text) for word in words)

    groups: list[list[_Word]] = []
    for word in words:
        previous = groups[-1][-1] if groups else None
        if (
            previous is None
            or word.new_speaker
            or _ends_sentence(previous.text, word.text)
            or word.start_ms - previous.end_ms >= max_gap_ms
            or (word.new_cue and not has_ending)
        ):
            groups.append([])
        groups[-1].append(word)

    sentences = [part for group in groups for part in _split_long(group)]
    return [
        {
            "text": " ".join(word.text for word in group),
            "start_ms": min(word.start_ms for word in group),
            "end_ms": max(word.end_ms for word in group),
        }
        for group in sentences
        # "..."처럼 글자가 없는 문장은 뺀다
        if any(char.isalnum() for word in group for char in word.text)
    ]


def parse_subtitle(data: bytes) -> list[dict]:
    """올린 자막 파일의 내용(bytes)을 문장 목록으로 바꾼다."""
    return to_sentences(read_cues(decode(data)))


def main() -> int:
    parser = argparse.ArgumentParser(description="SRT·VTT 자막을 문장으로 나눈다")
    parser.add_argument("path", type=Path, help="자막 파일 (.srt 또는 .vtt)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sentences = parse_subtitle(args.path.read_bytes())
    except (OSError, ValueError) as error:
        print(f"읽지 못했습니다: {error}", file=sys.stderr)
        return 1
    for sentence in sentences:
        print(json.dumps(sentence, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
