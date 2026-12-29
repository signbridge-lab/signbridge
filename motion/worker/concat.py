"""단어 동작을 순서대로 이어 붙이고 단어별 프레임 구간을 계산한다.

단어 사이에는 빈 구간(값이 None인 프레임)만 둔다. 빈 구간을 부드럽게 채우는 블렌딩은
아바타(김형준)가 맡으므로 여기서는 앞뒤 자세를 복사하거나 보간하지 않는다.
"""

from __future__ import annotations

from motion.worker.clips import Clip, Frame


def gap_frames(gap_seconds: float, fps: float) -> int:
    return max(0, round(gap_seconds * fps))


def concatenate(clips: list[Clip], gap: int) -> tuple[list[Frame | None], list[dict]]:
    """프레임 목록과 sign.motion의 segments를 돌려준다. end_frame은 그 단어의 마지막 프레임 번호."""
    frames: list[Frame | None] = []
    segments: list[dict] = []
    for clip in clips:
        if not clip.frames:
            raise ValueError(f"{clip.gloss}: 프레임이 없는 클립")
        if frames:
            frames.extend([None] * gap)
        start = len(frames)
        frames.extend(clip.frames)
        segments.append(
            {"gloss": clip.gloss, "start_frame": start, "end_frame": len(frames) - 1}
        )
    return frames, segments
