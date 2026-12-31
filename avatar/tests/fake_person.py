"""손으로 만든 가짜 키포인트. 실제 키포인트(ASL Citizen)는 레포에 넣지 않는다.

좌표는 사람 기준(오른손 쪽 +X, 앞 +Y, 위 +Z, m)으로 적고 여기서 MediaPipe 모양으로 바꾼다.
"""

import json
from pathlib import Path

import numpy as np

TRACE = "6f1c2a90-3b5e-4d7a-9c41-2e8b7f0d5a13"
EXAMPLES = (
    Path(__file__).resolve().parents[2] / "shared" / "schemas" / "examples" / "valid"
)
ASPECT, METERS_PER_SCREEN = 4 / 3, 1.2
FAN = {5: 0.025, 9: 0.008, 13: -0.010, 17: -0.026}  # 손가락 뿌리의 검지 쪽 자리


SIZES = {  # 점 하나의 값 개수
    "pose": 4,
    "pose_world": 3,
    "left_hand": 3,
    "right_hand": 3,
    "left_hand_world": 3,
    "right_hand_world": 3,
    "blendshapes": 1,
}


def unit(v):
    return np.asarray(v, float) / np.linalg.norm(v)


def hand(up=(0, 0, 1), palm=(0, 1, 0), folded=(), side="R"):
    """손목 기준 21점. up = 손끝 쪽, palm = 손바닥이 보는 쪽, folded = 접은 손가락 번호(1 검지~4 새끼)."""
    up, palm = unit(up), unit(palm)
    index = np.cross(palm, up) * (1 if side == "L" else -1)  # 검지가 있는 쪽
    points = np.zeros((21, 3))
    for k, (along, out) in enumerate(
        ((0.03, 0.03), (0.05, 0.05), (0.07, 0.06), (0.09, 0.065))
    ):
        points[1 + k] = up * along + index * out + palm * 0.01
    for finger, (root, across) in enumerate(FAN.items(), 1):
        at = up * 0.09 + index * across
        points[root] = at
        for k, length in enumerate((0.040, 0.025, 0.020)):
            bend = np.radians((80, 170, 200)[k] if finger in folded else 0)
            at = at + (up * np.cos(bend) + palm * np.sin(bend)) * length
            points[root + 1 + k] = at
    return points


def frame(right=None, left=None, blendshapes=None):
    """right/left = (손목 자리, hand() 결과). 어깨 가운데가 원점."""
    body = np.zeros((33, 3))
    body[0] = 0, 0.10, 0.20  # 코
    body[[2, 5]] = (-0.03, 0.08, 0.235), (0.03, 0.08, 0.235)
    body[[7, 8]] = (-0.075, 0, 0.21), (0.075, 0, 0.21)
    body[[9, 10]] = (-0.02, 0.09, 0.165), (0.02, 0.09, 0.165)
    body[[11, 12]] = (-0.18, 0, 0), (0.18, 0, 0)
    body[[13, 14]] = (-0.22, 0, -0.28), (0.22, 0, -0.28)
    body[[15, 16]] = (-0.22, 0.05, -0.52), (0.22, 0.05, -0.52)
    result = {"blendshapes": blendshapes or [0.0] * 52}
    for name, wrist, given in (("right_hand", 16, right), ("left_hand", 15, left)):
        result[name] = result[f"{name}_world"] = None
        if given is not None:
            body[wrist] = given[0]
            result[name] = _screen(given[0] + given[1]).ravel().tolist()
            result[f"{name}_world"] = _camera(given[1]).ravel().tolist()
    pose = np.concatenate([_screen(body), np.ones((33, 1))], 1)
    return result | {
        "pose": pose.ravel().tolist(),
        "pose_world": _camera(body).ravel().tolist(),
    }


def _camera(points):
    return np.stack([-points[:, 0], -points[:, 2], -points[:, 1]], -1)


def _screen(points):
    x, y, z = _camera(points).T / METERS_PER_SCREEN
    return np.stack([0.5 + x / ASPECT, 0.4 + y, z], -1)


def to_shoulder(message, document, aspect=ASPECT):
    """mediapipe-raw 문서를 제안 0004의 계산대로 shoulder-v1로 바꾼다 (단어마다 기준 하나)."""
    frames = list(document["frames"])
    for segment in message["payload"]["segments"]:
        span = range(segment["start_frame"], segment["end_frame"] + 1)
        clip = [
            {k: v and np.reshape(v, (len(v) // SIZES[k], -1)) for k, v in f.items()}
            for f in (frames[i] for i in span)
        ]
        solid = [f["pose_world"] for f in clip]
        flat = [f["pose"][:, :2] * [aspect, 1] for f in clip]
        length = np.median([np.linalg.norm(p[11] - p[12]) for p in solid])
        width = np.median([np.linalg.norm(p[11] - p[12]) for p in flat])
        middle = np.median([(p[11] + p[12]) / 2 for p in flat], axis=0)
        for i, f in zip(span, clip, strict=True):
            body = f["pose_world"]
            center = (body[11] + body[12]) / 2
            new = {"blendshapes": frames[i]["blendshapes"]}
            new["pose_world"] = (body - center) / length
            for side, wrist in (("left_hand", 15), ("right_hand", 16)):
                shape = f[f"{side}_world"]
                if shape is not None:
                    shape = (body[wrist] + shape - shape[0] - center) / length
                new[f"{side}_world"] = shape
            for name in ("pose", "left_hand", "right_hand"):
                points = f[name]
                if points is not None:
                    points = points.copy()
                    points[:, :2] = (points[:, :2] * [aspect, 1] - middle) / width
                    points[:, 2] *= aspect / width
                new[name] = points
            frames[i] = {
                k: v.ravel().tolist() if isinstance(v, np.ndarray) else v
                for k, v in new.items()
            }
    return document | {"version": 1, "coords": "shoulder-v1", "frames": frames}


def sentence(words, sentence_type="statement", gap=6):
    """words = [(글로스, 프레임 목록)] → (sign.motion 메시지, 키포인트 문서)."""
    message = json.loads((EXAMPLES / "sign.motion.json").read_text(encoding="utf-8"))
    frames, segments = [], []
    for gloss, clip in words:
        if frames:
            frames += [None] * gap
        start = len(frames)
        frames += clip
        segments.append(
            {"gloss": gloss, "start_frame": start, "end_frame": len(frames) - 1}
        )
    message["payload"] |= {"segments": segments, "sentence_type": sentence_type}
    document = {
        "version": 0,
        "trace_id": TRACE,
        "fps": 30,
        "frame_count": len(frames),
        "coords": "mediapipe-raw",
        "frames": frames,
    }
    return message, document
