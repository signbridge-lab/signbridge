"""영상을 만들 때 단계별 처리 시간이 남고 표로 나오는지 확인한다."""

import json
import re

from server import render_song, stage_times

METRICS = {
    "$ref": "https://signbridge-lab.github.io/signbridge/schemas/topics/metrics.schema.json"
}


def records():
    return [json.loads(line) for line in stage_times.log_path().read_text("utf-8").splitlines()]


def test_each_sentence_leaves_its_stage_times(modules, gloss_schema, capsys):
    assert render_song.main(["--lines", "1", "2"]) == 0

    saved = records()
    for message in saved:
        gloss_schema.evolve(schema=METRICS).validate(message)
    steps = [(m["trace_id"], m["payload"]["stage"], m["payload"]["event"]) for m in saved]
    assert steps == [
        (gloss["trace_id"], stage, event)
        for gloss in modules.glosses
        for stage in ("motion", "avatar")
        for event in ("start", "done")
    ]
    assert saved[3]["payload"]["extra"] == {"video_ms": 4000}

    capsys.readouterr()
    assert stage_times.main() == 0
    out = capsys.readouterr().out
    assert re.search(r"\| 모션 만들기 \| 2 \| 0 \| \d+\.\d\d초 \| \d+\.\d\d초 \|", out)
    assert re.search(r"\| 렌더링 \| 2 \| 0 \|", out)
    assert "영상 1초를 렌더링하는 데 평균" in out


def test_failed_stage_is_counted_without_a_time(modules):
    modules.bad_word = "DIAMOND"  # 4번째 줄에만 있다
    assert render_song.main(["--lines", "4"]) == 1
    assert [m["payload"]["event"] for m in records()] == ["start", "fail"]
    assert "| 모션 만들기 | 0 | 1 | - | - |" in stage_times.report(records())


def test_report_uses_the_median_and_video_length():
    def done(stage, duration_ms, **extra):
        payload = {"stage": stage, "event": "done", "duration_ms": duration_ms, "extra": extra}
        return {"payload": payload}

    table = stage_times.report(
        [done("avatar", ms, video_ms=5000) for ms in (4000, 6000, 20000)]
    )
    assert "| 렌더링 | 3 | 0 | 6.00초 | 20.00초 |" in table
    assert "평균 2.00초" in table


def test_video_is_still_made_when_times_cannot_be_saved(modules, monkeypatch, tmp_path):
    monkeypatch.setattr(stage_times, "log_path", lambda: tmp_path)  # 폴더에는 쓸 수 없다
    assert render_song.main(["--lines", "1"]) == 0


def test_report_without_records(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("SIGNBRIDGE_MEDIA_DIR", str(tmp_path))
    assert stage_times.main() == 1
    assert "기록이 없음" in capsys.readouterr().out
