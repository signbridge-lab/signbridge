"""표정 수치(MediaPipe 52개)와 문장 종류 → 인형의 표정·고갯짓·눈길.

원본 표정을 옮긴 위에 `sentence_type`의 문법 표정을 덧입힌다 (지침서 6장 7번).
세기와 고개 각도는 제안값이고 ASL 사용자 검수 전이다. 문법 표정의 방향은 Neidle 외(1996)를 따랐다:
예-아니오 의문 = 눈썹 올림, wh 의문 = 눈썹 내림, 부정 = 고개 젓기와 찡그린 눈썹.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from avatar.renderer.geometry import despike, fill_missing, smooth, smoothstep
from avatar.renderer.keypoints import SignMotion

# MediaPipe 표정 수치의 순서
BLENDSHAPES = [
    "_neutral",
    "browDownLeft",
    "browDownRight",
    "browInnerUp",
    "browOuterUpLeft",
    "browOuterUpRight",
    "cheekPuff",
    "cheekSquintLeft",
    "cheekSquintRight",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "eyeLookDownLeft",
    "eyeLookDownRight",
    "eyeLookInLeft",
    "eyeLookInRight",
    "eyeLookOutLeft",
    "eyeLookOutRight",
    "eyeLookUpLeft",
    "eyeLookUpRight",
    "eyeSquintLeft",
    "eyeSquintRight",
    "eyeWideLeft",
    "eyeWideRight",
    "jawForward",
    "jawLeft",
    "jawOpen",
    "jawRight",
    "mouthClose",
    "mouthDimpleLeft",
    "mouthDimpleRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "mouthFunnel",
    "mouthLeft",
    "mouthLowerDownLeft",
    "mouthLowerDownRight",
    "mouthPressLeft",
    "mouthPressRight",
    "mouthPucker",
    "mouthRight",
    "mouthRollLower",
    "mouthRollUpper",
    "mouthShrugLower",
    "mouthShrugUpper",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthStretchLeft",
    "mouthStretchRight",
    "mouthUpperUpLeft",
    "mouthUpperUpRight",
    "noseSneerLeft",
    "noseSneerRight",
]

# 인형 표정 = 원본 수치 평균 x 세기. 쉴 때도 0이 아닌 수치는 그 단어의 가장 편한 얼굴을 빼고 쓴다.
SOURCES = {
    "browInnerUp": (("browInnerUp",), 1.0, True),
    "browOuterUp": (("browOuterUpLeft", "browOuterUpRight"), 1.2, True),
    "browDown": (("browDownLeft", "browDownRight"), 1.2, True),
    "blinkL": (("eyeBlinkLeft",), 1.3, True),
    "blinkR": (("eyeBlinkRight",), 1.3, True),
    "wide": (("eyeWideLeft", "eyeWideRight"), 1.5, True),
    "squint": (("eyeSquintLeft", "eyeSquintRight"), 0.8, True),
    "smile": (("mouthSmileLeft", "mouthSmileRight"), 1.0, False),
    "frown": (("mouthFrownLeft", "mouthFrownRight"), 1.5, False),
    "jaw": (("jawOpen",), 1.0, False),
    "pucker": (("mouthPucker",), 0.8, True),
    "press": (("mouthPressLeft", "mouthPressRight"), 0.8, True),
    "sneer": (("noseSneerLeft", "noseSneerRight"), 1.5, False),
    "cheek": (("cheekSquintLeft", "cheekSquintRight"), 1.0, False),
}
SHAPES = tuple(SOURCES)

# 문장 종류 → (표정, 고개 (숙임, 기울임, 돌림) 도, 시작 세기, 끝 세기)
GRAMMAR = {
    "yn_question": (
        {"browOuterUp": 0.95, "browInnerUp": 0.85, "wide": 0.45},
        (6, 0, 0),
        (0.6, 1.0),
    ),
    "wh_question": ({"browDown": 0.90, "squint": 0.38}, (5, 5, 0), (0.8, 1.0)),
    "negation": (
        {"browDown": 0.60, "frown": 0.50, "squint": 0.22, "sneer": 0.2},
        (2, 0, 0),
        (1.0, 0.6),
    ),
}
SHAKE_DEGREES, SHAKE_PER_SECOND = 11.0, 1.7
VIEWER = np.array([10.5, -2.0])  # 인형이 볼 때 카메라가 있는 쪽 (좌우, 위아래 도)
REST_SMILE = 0.06


@dataclass
class FaceMotion:
    shapes: np.ndarray  # (N, 표정 14개) 0~1
    head: np.ndarray  # (N, 3) 고개 숙임, 기울임, 돌림 (도)
    gaze: np.ndarray  # (N, 2) 눈길 좌우, 위아래 (도)

    def at(self, frame: int) -> dict[str, float]:
        row = self.shapes[frame]
        return {n: float(v) for n, v in zip(SHAPES, row, strict=True) if v > 1e-3}


def express(motion: SignMotion, lead: int, hand_clearance: np.ndarray) -> FaceMotion:
    """hand_clearance: 프레임마다 손이 얼굴 가운데에서 떨어진 거리(m). 닿아 있을 때는 고개를 덜 움직인다."""
    count = motion.frame_count + 2 * lead
    shapes = _from_source(motion, lead, count)
    head = np.zeros((count, 3))
    free = smooth(smoothstep((hand_clearance - 0.15) / 0.07), 4)
    if motion.sentence_type in GRAMMAR:
        values, tilt, strength = GRAMMAR[motion.sentence_type]
        first = motion.segments[0].start + lead
        last = motion.segments[-1].end + lead
        t = np.arange(count)
        amount = np.minimum(
            smoothstep((t - first + 8) / 8), smoothstep((last + 8 - t) / 8)
        )
        amount = amount * np.interp(t, [first, last], strength)
        for name, value in values.items():
            at = SHAPES.index(name)
            shapes[:, at] = np.maximum(shapes[:, at], value * amount)
        head += amount[:, None] * tilt
        if motion.sentence_type == "negation":
            turn = np.sin((t - first) / 30 * 2 * np.pi * SHAKE_PER_SECOND)
            head[:, 2] += SHAKE_DEGREES * turn * amount
    head = smooth(head * free[:, None], 1.5)
    _settle_conflicts(shapes)
    # 고개가 움직여도 눈은 보는 사람 쪽을 본다.
    gaze = VIEWER + np.stack([head[:, 2], 0.8 * head[:, 0]], 1)
    return FaceMotion(np.clip(shapes, 0, 1), head, np.clip(gaze, (-28, -8), (28, 8)))


def _from_source(motion: SignMotion, lead: int, count: int) -> np.ndarray:
    out = np.full((count, len(SHAPES)), np.nan)
    raw = motion.arrays["blendshapes"]
    for segment in motion.segments:
        part = raw[segment.start : segment.end + 1]
        known = ~np.isnan(part[:, 0])
        if not known.any():
            continue
        part = fill_missing(part, known)
        for i, (names, strength, from_rest) in enumerate(SOURCES.values()):
            value = part[:, [BLENDSHAPES.index(n) for n in names]].mean(1)
            if from_rest:
                value = value - np.percentile(value, 20)
            at = slice(segment.start + lead, segment.end + 1 + lead)
            if names[0].startswith("eyeBlink"):
                out[at, i] = smooth(value * strength, 0.6)
            else:
                out[at, i] = despike(value * strength, 1.8)
    known = ~np.isnan(out[:, 0])
    # 문장 앞뒤는 편한 얼굴에서 시작하고 끝난다.
    known[[0, -1]] = True
    out[0] = np.nan_to_num(out[0])
    out[-1] = np.nan_to_num(out[-1])
    return np.clip(fill_missing(out, known), 0, 1)


def _settle_conflicts(shapes: np.ndarray) -> None:
    """서로 반대인 표정이 한꺼번에 나와 얼굴이 뭉개지지 않게 줄인다."""
    column = {name: shapes[:, i] for i, name in enumerate(SHAPES)}
    column["browInnerUp"] *= 1 - 0.75 * np.minimum(column["browDown"], 1)
    column["browOuterUp"] *= 1 - 0.65 * np.minimum(column["browDown"], 1)
    column["smile"] *= 1 - 0.9 * np.minimum(column["frown"] * 1.3, 1)
    column["wide"] *= 1 - 0.7 * np.minimum(column["squint"], 1)
    np.maximum(column["smile"], REST_SMILE, out=column["smile"])
