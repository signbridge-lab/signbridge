"""sign.motion + 키포인트 문서 → MP4. HTTP(`app.py`)와 명령줄(`__main__.py`)이 같이 쓴다."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from avatar.renderer.doll import FINGERS, Doll
from avatar.renderer.expression import FaceMotion, express
from avatar.renderer.fingerspelling import letter_of
from avatar.renderer.geometry import smooth
from avatar.renderer.keypoints import SignMotion
from avatar.renderer.retarget import LEAD_FRAMES, Retargeter
from avatar.renderer.stage import Stage
from avatar.renderer.video import write_video

CAMERA_FRAMES = 10  # 카메라가 움직이는 데 걸리는 시간의 절반쯤
FACE_CENTER = np.array([0, 0.02, 1.65])


@dataclass
class Performance:
    """그리기 직전의 문장 하나: 뼈 회전·자리와 표정."""

    rotation: np.ndarray  # (N, 뼈, 3, 3)
    origin: np.ndarray  # (N, 뼈, 3)
    face: FaceMotion
    closeness: np.ndarray  # (N,) 카메라가 다가간 정도 (0 평소, 1 지문자)

    def __len__(self) -> int:
        return len(self.rotation)


class Renderer:
    """Stage와 같은 이유로 한 스레드에서만 쓴다."""

    def __init__(self):
        self.doll = Doll()
        self.retarget = Retargeter(self.doll)
        self.stage = Stage(self.doll)

    def render(self, motion: SignMotion, path: Path) -> int:
        """MP4를 쓰고 프레임 수를 돌려준다."""
        performance = perform(self.doll, self.retarget, motion)
        write_video(path, self.pictures(performance))
        return len(performance)

    def pictures(self, performance: Performance) -> Iterator[bytes]:
        for n in range(len(performance)):
            yield self.picture(performance, n)

    def picture(self, performance: Performance, frame: int) -> bytes:
        face = performance.face
        vertices, normals = self.doll.face(face.at(frame), face.gaze[frame])
        surface = self.doll.skin(
            performance.rotation[frame], performance.origin[frame], vertices, normals
        )
        return self.stage.draw(*surface, performance.closeness[frame])


def perform(doll: Doll, retarget: Retargeter, motion: SignMotion) -> Performance:
    right, left = retarget(motion)
    still = np.zeros((len(right.hand), 3))
    _, origin = doll.bone_transforms(right, left, still)
    tips = [
        f"{part}{s}" for s in "RL" for part in ("hand", *(f"{f}3" for f in FINGERS))
    ]
    hands = origin[:, [doll.bones[bone] for bone in tips]]
    clearance = np.linalg.norm(hands - FACE_CENTER, axis=2).min(1)
    face = express(motion, LEAD_FRAMES, clearance)
    rotation, origin = doll.bone_transforms(right, left, face.head)
    return Performance(rotation, origin, face, _closeness(motion, len(rotation)))


def _closeness(motion: SignMotion, count: int) -> np.ndarray:
    """지문자가 시작하기 전에 다가가고 끝난 뒤에 물러난다. 글자 사이의 짧은 틈에서는 그대로 있는다."""
    close = np.zeros(count)
    for segment in motion.segments:
        if letter_of(segment.gloss):
            first = segment.start + LEAD_FRAMES - CAMERA_FRAMES
            close[first : segment.end + LEAD_FRAMES + CAMERA_FRAMES + 1] = 1
    return smooth(close, CAMERA_FRAMES / 2.5)
