import json
from pathlib import Path

import pytest

from audio.subtitle_parser import decode, parse_subtitle, read_cues

REPO = Path(__file__).resolve().parents[2]


def srt(*cues: tuple[str, str, str]) -> bytes:
    blocks = [f"{i}\n{a} --> {b}\n{text}\n" for i, (a, b, text) in enumerate(cues, 1)]
    return "\n".join(blocks).encode()


def one_cue(text: str) -> list[str]:
    data = srt(("00:00:01,000", "00:00:05,000", text))
    return [sentence["text"] for sentence in parse_subtitle(data)]


def test_joins_a_sentence_over_two_cues():
    data = srt(
        ("00:00:01,000", "00:00:02,500", "The girl had"),
        ("00:00:02,600", "00:00:04,000", "a small cat."),
    )
    assert parse_subtitle(data) == [
        {"text": "The girl had a small cat.", "start_ms": 1000, "end_ms": 4000}
    ]


def test_splits_two_sentences_in_one_cue_without_overlap():
    data = srt(("00:00:00,000", "00:00:04,000", "The cat ran. The boy ran."))
    first, second = parse_subtitle(data)
    assert (first["text"], second["text"]) == ("The cat ran.", "The boy ran.")
    assert first["start_ms"] == 0 and second["end_ms"] == 4000
    assert 0 < first["end_ms"] <= second["start_ms"] < 4000


def test_reads_vtt_header_note_style_and_settings():
    data = (
        b"WEBVTT - title\n\nNOTE this is\na note\n\nSTYLE\n::cue { color: red }\n\n"
        b"intro\n00:01.000 --> 00:02.000 align:start position:0%\n<v Mary>Hello, cat.</v>\n\n"
        b"01:00:03.000 --> 01:00:04.000\nI am <00:03.500><c>happy</c>.\n"
    )
    assert parse_subtitle(data) == [
        {"text": "Hello, cat.", "start_ms": 1000, "end_ms": 2000},
        {"text": "I am happy.", "start_ms": 3603000, "end_ms": 3604000},
    ]


def test_lyrics_without_punctuation_keep_one_sentence_per_cue():
    data = srt(
        ("00:00:01,000", "00:00:03,000", "♪ Row row row your boat ♪"),
        ("00:00:03,000", "00:00:05,000", "♪ Row row row your boat ♪"),
    )
    assert [s["text"] for s in parse_subtitle(data)] == ["Row row row your boat"] * 2


def cues_every_3s(*texts: str) -> bytes:
    def clock(second: int) -> str:
        return f"00:{second // 60:02}:{second % 60:02},000"

    return srt(*((clock(3 * i), clock(3 * i + 3), t) for i, t in enumerate(texts)))


def test_lyrics_with_one_exclamation_do_not_become_one_sentence():
    lines = ["twinkle little star tonight"] * 40 + ["Hey!"]
    sentences = parse_subtitle(cues_every_3s(*lines))
    assert [s["text"] for s in sentences] == lines
    assert sentences[1]["start_ms"] == 3000 and sentences[1]["end_ms"] == 6000


def test_splits_only_the_long_part():
    lyrics = ["Twinkle little star tonight"] * 10
    data = cues_every_3s("The girl had", "a small cat.", *lyrics, "Hey!")
    texts = [s["text"] for s in parse_subtitle(data)]
    assert texts == ["The girl had a small cat.", *lyrics, "Hey!"]


def test_keeps_a_30_word_story_sentence_over_many_cues():
    cues = ["and then he ran home"] * 5 + ["and then he ran home."]
    [sentence] = parse_subtitle(cues_every_3s(*cues))
    assert len(sentence["text"].split()) == 30


def test_drops_sentences_without_letters():
    assert one_cue("Hello there.\n...") == ["Hello there."]


def test_long_pause_starts_a_new_sentence():
    data = srt(
        ("00:00:01,000", "00:00:02,000", "The end"),
        ("00:00:05,000", "00:00:06,000", "Good night."),
    )
    assert [s["text"] for s in parse_subtitle(data)] == ["The end", "Good night."]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Mr. Geppetto had no money.", ["Mr. Geppetto had no money."]),
        ("J. M. Barrie wrote it.", ["J. M. Barrie wrote it."]),
        ('"Help!" he cried. He ran.', ['"Help!" he cried.', "He ran."]),
        (
            'He said, "Go home." The boy cried.',
            ['He said, "Go home."', "The boy cried."],
        ),
        ("It is I. Come in!", ["It is I.", "Come in!"]),
        ("Wait... what is that?", ["Wait... what is that?"]),
        ("- Where are you\n- I am here.", ["Where are you", "I am here."]),
        ("NARRATOR: The fox ran.", ["The fox ran."]),
        ("NARRATOR:\nThe fox ran.", ["The fox ran."]),
        ("[door slams] The fox ran.", ["The fox ran."]),
        ("{\\an8}<i>The fox</i>\nran &amp; hid.", ["The fox ran & hid."]),
    ],
)
def test_sentence_rules(text, expected):
    assert one_cue(text) == expected


def test_drops_cues_that_are_only_sound():
    assert one_cue("(laughing)") == []
    assert one_cue("[music]") == []


def test_reads_cues_without_blank_lines_and_keeps_spoken_numbers():
    text = (
        "1\n00:00:01,000 --> 00:00:02,000\nI see\n"
        "2\n00:00:02,000 --> 00:00:03,000\n10\n\n"
        "3\n00:00:03,000 --> 00:00:04,000\nfish.\n"
    )
    assert [s["text"] for s in parse_subtitle(text.encode())] == ["I see 10 fish."]


def test_sorts_cues_by_time():
    data = srt(
        ("00:00:03,000", "00:00:04,000", "Two."),
        ("00:00:01,000", "00:00:02,000", "One."),
    )
    assert [s["text"] for s in parse_subtitle(data)] == ["One.", "Two."]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_decodes_common_encodings(encoding):
    assert decode("Café — I’m here.\r\n".encode(encoding)) == "Café — I’m here.\r\n"


def test_rejects_wrong_files():
    with pytest.raises(ValueError, match="찾지 못했습니다"):
        parse_subtitle(b"just text")
    with pytest.raises(ValueError, match="늦습니다"):
        read_cues("00:00:05,000 --> 00:00:01,000\nHi.")


def test_output_has_the_fields_of_input_raw_text_segment():
    path = REPO / "shared/schemas/topics/input.raw.schema.json"
    segment = json.loads(path.read_text(encoding="utf-8"))["$defs"]["text_segment"]
    [sentence] = parse_subtitle(srt(("00:00:01,000", "00:00:02,000", "Hi.")))
    assert set(sentence) == set(segment["required"])
    assert isinstance(sentence["start_ms"], int) and isinstance(sentence["end_ms"], int)
