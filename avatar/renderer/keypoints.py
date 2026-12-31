"""모션 워커의 결과(`sign.motion` 메시지 + Redis 키포인트 문서)를 읽어 배열로 바꾼다.

문서 모양은 motion/README.md "주고받는 것"에 있다. 못 잡은 값과 단어 사이 빈 구간은 NaN이 된다.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

RAW = "mediapipe-raw"  # x는 화면 가로가 1, y는 화면 세로가 1
SHOULDER = "shoulder-v1"  # 어깨 가운데가 0, 어깨 너비가 1 (제안 0004, 확정 전)
VERSIONS = {RAW: 0, SHOULDER: 1}  # 좌표 이름 → 문서의 version
FPS = 30
MAX_FRAMES = 3000  # 100초. 한 문장이 이보다 길면 잘못된 입력으로 본다.
SHAPES = {
    "pose": (33, 4),
    "pose_world": (33, 3),
    "left_hand": (21, 3),
    "right_hand": (21, 3),
    "left_hand_world": (21, 3),
    "right_hand_world": (21, 3),
    "blendshapes": (52,),
}


class InvalidMotion(ValueError):
    """형식이 맞지 않는 입력. 다시 시도해도 소용없다."""


@dataclass
class Segment:
    gloss: str
    start: int
    end: int  # 마지막 프레임 번호 (포함)


@dataclass
class SignMotion:
    trace_id: str
    sentence_type: str
    segments: list[Segment]
    frame_count: int
    coords: str  # RAW 또는 SHOULDER
    arrays: dict[str, np.ndarray]  # SHAPES의 이름 → (프레임, ...)


def read_motion(message: dict, document: dict) -> SignMotion:
    """메시지와 키포인트 문서가 서로 맞는지 확인하고 묶는다. 메시지는 스키마 검사를 통과한 것이어야 한다."""
    trace_id, payload = message["trace_id"], message["payload"]
    if payload["keypoints_key"] != f"motion:{trace_id}":
        raise InvalidMotion("keypoints_key가 trace_id와 다름")
    if not isinstance(document, dict):
        raise InvalidMotion("키포인트 문서가 JSON 객체가 아님")
    coords = document.get("coords")
    if not isinstance(coords, str) or coords not in VERSIONS:
        raise InvalidMotion(f"coords가 {list(VERSIONS)} 가운데 하나가 아님: {coords!r}")
    expected = {"version": VERSIONS[coords], "trace_id": trace_id}
    for name, value in expected.items():
        if document.get(name) != value:
            raise InvalidMotion(f"{name}이 {value!r}가 아님: {document.get(name)!r}")
    if payload["fps"] != FPS or document.get("fps") != FPS:
        raise InvalidMotion(f"초당 {FPS}프레임만 받음")
    frames = document.get("frames")
    if not isinstance(frames, list) or len(frames) != document.get("frame_count"):
        raise InvalidMotion("frames 개수가 frame_count와 다름")
    if len(frames) > MAX_FRAMES:
        raise InvalidMotion(f"프레임이 {MAX_FRAMES}개보다 많음")

    segments, after = [], 0
    for item in payload["segments"]:
        segment = Segment(item["gloss"], item["start_frame"], item["end_frame"])
        if not after <= segment.start <= segment.end < len(frames):
            raise InvalidMotion(f"{segment.gloss}: 프레임 구간이 잘못됨")
        after = segment.end + 1
        segments.append(segment)
    arrays = {name: _stack(frames, name, shape) for name, shape in SHAPES.items()}
    return SignMotion(
        trace_id, payload["sentence_type"], segments, len(frames), coords, arrays
    )


def _stack(frames: list, name: str, shape: tuple[int, ...]) -> np.ndarray:
    out = np.full((len(frames), *shape), np.nan)
    for i, frame in enumerate(frames):
        values = frame.get(name) if isinstance(frame, dict) else None
        if values is None:
            continue
        try:
            row = np.asarray(values, float).reshape(shape)
        except (TypeError, ValueError):
            raise InvalidMotion(f"{i}번 프레임 {name}의 값 개수가 다름") from None
        if not np.isfinite(row).all():
            raise InvalidMotion(f"{i}번 프레임 {name}에 숫자가 아닌 값이 있음")
        out[i] = row
    return out
