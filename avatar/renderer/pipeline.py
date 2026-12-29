"""sign.motion + 키포인트 문서 → MP4. HTTP(`app.py`)와 명령줄(`__main__.py`)이 같이 쓴다."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from avatar.renderer.doll import FINGERS, Doll
from avatar.renderer.expression import FaceMotion, express
from avatar.renderer.keypoints import SignMotion
from avatar.renderer.retarget import LEAD_FRAMES, Retargeter
from avatar.renderer.stage import Stage
from avatar.renderer.video import write_video

FACE_CENTER = np.array([0, 0.02, 1.65])


@dataclass
class Performance:
    """그리기 직전의 문장 하나: 뼈 회전·자리와 표정."""

    rotation: np.ndarray  # (N, 뼈, 3, 3)
    origin: np.ndarray  # (N, 뼈, 3)
    face: FaceMotion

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
        return self.stage.draw(*surface)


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
    return Performance(rotation, origin, face)
