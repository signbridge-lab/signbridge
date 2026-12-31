"""키포인트 → 인형의 팔·손 동작.

1. 단어마다 화면 좌표를 어깨·얼굴 기준으로 인형 몸에 맞추고, 손 방향과 손가락은 손 3D 점에서 구한다.
2. 닿는 단어는 손을 몸이나 반대 손까지 당긴다.
3. 단어 사이 빈 구간과 손을 못 찾은 프레임을 부드럽게 잇는다. 안 쓰는 손은 내린다.
4. 어깨-팔꿈치-손목을 풀고(IK), 손목·손가락은 사람 관절 범위를 넘지 않게 한다.

왼팔은 좌우를 뒤집어 오른팔처럼 계산한다. 뒤집힌 좌표를 여기서는 "팔 좌표"라고 부른다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d
from scipy.spatial.transform import Rotation, Slerp

from avatar.renderer.doll import FINGERS, MIRROR, ArmMotion, Doll, wrist_angles
from avatar.renderer.fingerspelling import (
    double_letter_slides,
    letter_of,
    letter_shape,
)
from avatar.renderer.geometry import (
    about,
    about_vector,
    angle_between,
    despike,
    fill_missing,
    frame_from,
    shortest_rotation,
    smooth,
    smoothstep,
    transpose,
    turn,
    unit,
)
from avatar.renderer.keypoints import RAW, Segment, SignMotion

LEAD_FRAMES = 14  # 문장 앞뒤에 붙이는, 손을 올리고 내리는 시간
RAISE_FRAMES = 12  # 쉬는 자세와 단어 사이를 오가는 시간
LONG_BREAK = 34  # 이보다 오래 안 쓰는 손은 내렸다가 다시 올린다
LETTER_TRIM = 3  # 지문자 앞뒤에서 이만큼 비워 다음 글자로 손 모양을 바꿀 시간을 둔다
DOUBLE_SLIDE = 0.035  # 같은 글자가 이어지면 손을 바깥으로 옮기는 거리(m)
MIN_HAND_SHARE = 0.12  # 단어에서 이 비율보다 적게 잡힌 손은 안 쓰는 손으로 본다

# MediaPipe 몸 점 번호
NOSE, EYES, EARS, MOUTH = 0, (2, 5), (7, 8), (9, 10)
SHOULDER, ELBOW, WRIST = {"R": 12, "L": 11}, {"R": 14, "L": 13}, {"R": 16, "L": 15}
HAND_NAME = {"R": "right_hand", "L": "left_hand"}

# 인형의 높이(m): 허리, 어깨, 턱, 입, 코, 눈, 눈썹, 머리 끝, 머리 위
DOLL_HEIGHTS = np.array([0.88, 1.42, 1.545, 1.588, 1.622, 1.647, 1.692, 1.763, 1.95])
DOLL_HALF_SHOULDER, DOLL_HALF_FACE = 0.185, 0.072
DEPTH_SCALE = 0.88  # MediaPipe의 깊이는 실제보다 크게 나온다

# 사람 관절 범위(도)
FLEX_LIMIT = np.array([(-22, 88), (0, 108), (0, 80)], float)
SPLAY_LIMIT = np.array([(-18, 18), (-12, 12), (-18, 18), (-18, 18)], float)
THUMB_BEND_LIMIT = np.array([(0, 58), (0, 80)], float)
THUMB_ROOT_LIMIT = 65.0
WRIST_LIMIT = np.array([(-84, 84), (-32, 20), (-65, 65)], float)

HAND_RADIUS = 0.011  # 손 점에서 살 겉면까지의 대략 두께


@dataclass
class HandClip:
    """한 단어에서 한 손의 동작 (팔 좌표). frames는 문장 안의 프레임 번호."""

    frames: np.ndarray
    wrist: np.ndarray  # (K, 3). _place_hands 전에는 손 점들이 있어야 할 자리 (K, 21, 3)
    hand: np.ndarray  # (K, 3, 3)
    fingers: np.ndarray  # (K, 18) 도: 네 손가락마다 굽힘 3·벌림 1, 엄지 굽힘 2
    thumb: np.ndarray  # (K, 3) 엄지 뿌리 회전 벡터
    points: np.ndarray  # (K, 21, 3) 손목 기준 손 점


@cache
def contact_words() -> dict[str, frozenset[str]]:
    path = Path(__file__).with_name("contact_words.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {kind: frozenset(data[kind]) for kind in ("body", "hands")}


class Retargeter:
    def __init__(self, doll: Doll):
        self.doll = doll
        wrist = doll.head("handR")
        names = [[f"{f}{k}R" for k in (1, 2, 3)] for f in FINGERS]
        self.finger_base = np.array([doll.head(n[0]) - wrist for n in names])
        bones = np.array([[doll.tail(b) - doll.head(b) for b in n] for n in names])
        self.finger_length = np.linalg.norm(bones, axis=-1)
        self.finger_rest = unit(bones)
        self.palm_rest = self._palm(
            self.finger_base[2], self.finger_base[1] - self.finger_base[4]
        )
        # 쉬는 자세의 부채꼴을 곧게 펴는 회전 (손가락마다)
        fan = np.degrees(
            np.arctan2(self.finger_rest[1:, 0, 1], self.finger_rest[1:, 0, 0])
        )
        self.unfan = about("z", -fan)
        curl = np.array([0, -0.85, -0.5])
        self.thumb_axis = unit(np.cross(self.finger_rest[0, 0], curl))
        self.clavicle_at = doll.head("clavR")
        self.shoulder_offset = doll.head("armAR") - self.clavicle_at
        self.upper_length = np.linalg.norm(doll.head("foreAR") - doll.head("armAR"))
        self.fore_length = np.linalg.norm(wrist - doll.head("foreAR"))
        self.rest_wrist = np.array([0.268, 0.045, 0.872])
        self.rest_hand = self._palm(
            np.array([0.10, 0.05, -1.0]), np.array([0.2, 1.0, 0.1])
        ) @ transpose(self.palm_rest)
        self.rest_fingers = np.concatenate([np.tile([18.0, 22, 12, 0], 4), [15, 15]])

    @staticmethod
    def _palm(along: np.ndarray, toward_index: np.ndarray) -> np.ndarray:
        """손바닥 좌표계: x = 손끝 쪽, y = 검지 쪽, z = 손등 쪽 (팔 좌표의 오른손)."""
        return frame_from(along, np.cross(along, toward_index))

    # ---- 문장 전체 -------------------------------------------------------

    def __call__(self, motion: SignMotion) -> tuple[ArmMotion, ArmMotion]:
        count = motion.frame_count + 2 * LEAD_FRAMES
        clips: dict[str, list[HandClip]] = {"R": [], "L": []}
        slides = double_letter_slides([s.gloss for s in motion.segments])
        for segment, slide in zip(motion.segments, slides, strict=True):
            hands = self.read_word(motion, segment)
            for clip in hands.values():
                clip.wrist = clip.wrist + [slide * DOUBLE_SLIDE, 0, 0]
            self.close_contacts(segment.gloss, hands)
            for side, clip in hands.items():
                clips[side].append(clip)
        right, left = (self.solve_arm(clips[side], count) for side in "RL")
        return right, left

    # ---- 단어 하나 -------------------------------------------------------

    def read_word(self, motion: SignMotion, segment: Segment) -> dict[str, HandClip]:
        part = slice(segment.start, segment.end + 1)
        a = {name: values[part].copy() for name, values in motion.arrays.items()}
        seen = ~np.isnan(a["pose"][:, 0, 0]) & ~np.isnan(a["pose_world"][:, 0, 0])
        if not seen.any():
            return {}
        pose = fill_missing(a["pose"][..., :2], seen)
        world = fill_missing(a["pose_world"], seen)
        # 어깨 기준 좌표는 x와 y의 단위가 이미 같다.
        aspect = _aspect(pose, world) if motion.coords == RAW else 1.0
        pose = pose * [aspect, 1]
        hands = _sort_hands(a, pose, aspect)

        body = _BodyScale(pose, world)
        found = {}
        for side in "RL":
            screen, shape = hands[side]
            known = ~np.isnan(screen[:, 0, 0]) & ~np.isnan(shape[:, 0, 0])
            if known.mean() < MIN_HAND_SHARE or known.sum() < 2:
                continue
            found[side] = self._read_hand(side, screen, shape, known, pose, body)
            found[side].frames = found[side].frames + segment.start + LEAD_FRAMES
        letter = letter_of(segment.gloss)
        if letter and found:  # 지문자는 한 손으로 쓴다. 더 높이 든 손이 쓰는 손이다
            side = max(found, key=lambda s: found[s].wrist[:, 0, 2].mean())
            return {side: self._spell(found[side], letter)}
        self._place_hands(found)
        return found

    def _spell(self, clip: HandClip, letter: str) -> HandClip:
        """손가락과 엄지를 글자의 표준 모양으로 바꾼다. 손 방향과 손목 자리는 그대로 둔다.

        손가락 자리까지 맞추면(_place_hands) 틀린 손가락 점과 글자마다 다른 모양에 손목이 밀려 이름을 쓸 때 손이 흔들린다.
        """
        trim = LETTER_TRIM if len(clip.frames) > 4 * LETTER_TRIM else 0
        keep = slice(trim, len(clip.frames) - trim)
        hand, wrist = clip.hand[keep], clip.wrist[keep, 0]
        shape, root = letter_shape(letter)
        fingers, thumb = (np.tile(v, (len(hand), 1)) for v in (shape, root))
        points = self.hand_points(hand, self.finger_rotations(hand, fingers, thumb))
        return HandClip(clip.frames[keep], wrist, hand, fingers, thumb, points)

    def _read_hand(self, side, screen, shape, known, pose, body) -> HandClip:
        """손 방향·손가락 각도와, 손 점들이 있어야 할 자리(wrist에 잠깐 담아 둠)를 구한다."""
        at = np.nonzero(known)[0]
        used = np.arange(at[0], at[-1] + 1)
        # 손을 못 찾은 프레임의 손목은 몸 점의 손목으로 이어 간다.
        from_body = pose[:, WRIST[side]]
        wrist = from_body + fill_missing(screen[:, 0] - from_body, known)
        spread = fill_missing(screen - screen[:, :1], known)
        picture = despike((wrist[:, None] + spread)[used])

        flip = MIRROR if side == "L" else 1.0
        local = fill_missing(shape - shape[:, :1], known)[used]
        local = despike(np.stack([-local[..., 0], -local[..., 2], -local[..., 1]], -1))
        local = local * flip
        palm = self._palm(local[:, 9] - local[:, 0], local[:, 5] - local[:, 17])
        hand = _hold_through_flips(palm @ transpose(self.palm_rest))
        fingers, thumb = self._finger_angles(local, hand)
        depth = despike(body.depth(WRIST[side]))[used, None] + local[..., 1] * body.size
        wanted = body.place(picture, depth, used) * flip
        rotations = self.finger_rotations(hand, fingers, thumb)
        points = self.hand_points(hand, rotations)
        return HandClip(used, wanted, hand, fingers, thumb, points)

    def _finger_angles(self, local, hand) -> tuple[np.ndarray, np.ndarray]:
        joints = local[:, 1:].reshape(-1, 5, 4, 3)
        bones = unit(np.diff(joints, axis=2))
        bones = np.einsum("nji,nfkj->nfki", hand, bones)  # 손 좌표로
        x, y, z = np.moveaxis(bones[:, 1:], -1, 0)
        # 벌림은 뿌리 마디가 손끝 쪽을 볼 때만 뜻이 있다 (주먹에서는 0으로).
        open_ = np.clip(np.hypot(x[..., 0], y[..., 0]) * 1.5 - 0.3, 0, 1)
        splay = np.degrees(np.arctan2(y[..., 0], np.maximum(np.abs(x[..., 0]), 0.2)))
        splay = np.clip(splay * open_, *SPLAY_LIMIT.T)
        s = np.radians(splay)[..., None]
        bend = np.degrees(np.arctan2(-z, x * np.cos(s) + y * np.sin(s)))
        bend = (bend + 90) % 360 - 90
        flex = np.diff(bend, axis=2, prepend=0)
        flex = np.clip((flex + 180) % 360 - 180, *FLEX_LIMIT.T)

        root = shortest_rotation(self.finger_rest[0, 0], bones[:, 0, 0])
        size = np.degrees(np.linalg.norm(root, axis=-1, keepdims=True))
        root = root * np.minimum(1, THUMB_ROOT_LIMIT / np.maximum(size, 1e-6))
        axis = turn(about_vector(root), self.thumb_axis)
        first, second, third = bones[:, 0, 0], bones[:, 0, 1], bones[:, 0, 2]
        bends = []
        for a, b in ((first, second), (second, third)):
            sine = (np.cross(a, b) * axis).sum(-1)
            bends.append(np.degrees(np.arctan2(sine, (a * b).sum(-1))))
        bends = np.clip(np.stack(bends, -1), *THUMB_BEND_LIMIT.T)
        four = np.concatenate([flex, splay[..., None]], -1).reshape(len(local), 16)
        return np.concatenate([four, bends], -1), root

    def finger_rotations(self, hand, fingers, thumb) -> np.ndarray:
        """관절 각도 → 손가락 뼈 회전 (N, 5, 3, 3, 3)."""
        four = fingers[:, :16].reshape(-1, 4, 4)
        root = hand[:, None] @ about("z", four[..., 3])
        bend = np.cumsum(four[..., :3], axis=-1)
        rest = root[:, :, None] @ about("y", bend) @ self.unfan[:, None]
        one = hand @ about_vector(thumb)
        two = one @ about_vector(np.radians(fingers[:, 16:17]) * self.thumb_axis)
        three = two @ about_vector(np.radians(fingers[:, 17:18]) * self.thumb_axis)
        return np.concatenate([np.stack([one, two, three], 1)[:, None], rest], 1)

    def hand_points(self, hand, rotations) -> np.ndarray:
        """손목 기준 손 21점 (MediaPipe 순서)."""
        base = turn(hand[:, None], self.finger_base)
        steps = turn(rotations, self.finger_rest * self.finger_length[..., None])
        joints = np.concatenate(
            [base[:, :, None], base[:, :, None] + np.cumsum(steps, axis=2)], 2
        )
        wrist = np.zeros((len(hand), 1, 3))
        return np.concatenate([wrist, joints.reshape(len(hand), 20, 3)], 1)

    def _place_hands(self, found: dict[str, HandClip]) -> None:
        """사람과 인형은 손 크기가 다르다. 얼굴이나 반대 손에 가까운 점일수록 제자리에 오게 손목을 정한다."""
        wanted = {side: clip.wrist for side, clip in found.items()}
        for side, clip in found.items():
            target = wanted[side]
            face = np.linalg.norm(target[..., [0, 2]] - [0, 1.63], axis=-1)
            near = np.maximum(face - 0.03, 0)
            if len(found) == 2:
                other = found["L" if side == "R" else "R"]
                mine, a, b = np.intersect1d(
                    clip.frames, other.frames, return_indices=True
                )
                if len(mine):
                    p = target[a][:, :, None, [0, 2]]
                    q = (wanted["L" if side == "R" else "R"][b] * MIRROR)[:, None]
                    gap = np.linalg.norm(p - q[..., [0, 2]], axis=-1).min(-1)
                    near[a] = np.minimum(near[a], gap)
            weight = 1 / (near + 0.05) ** 3
            weight = smooth(weight / weight.sum(1, keepdims=True), 1.5)
            offset = (target - clip.points) * weight[..., None]
            clip.wrist = offset.sum(1)

    # ---- 닿기 -----------------------------------------------------------

    def close_contacts(self, gloss: str, hands: dict[str, HandClip]) -> None:
        words = contact_words()
        if gloss in words["hands"] and len(hands) == 2:
            self._join_hands(hands["R"], hands["L"])
        if gloss in words["body"] and hands:
            pulls = {side: self._pull_to_body(clip) for side, clip in hands.items()}
            if gloss in words["hands"]:  # 두 손이 붙은 채로 몸에 닿는다
                pulls = dict.fromkeys(pulls, min(pulls.values()))
            for side, clip in hands.items():
                clip.wrist = clip.wrist - [0, pulls[side], 0]
        for clip in hands.values():
            clip.wrist = self.push_out(clip.wrist, clip.points)

    def _join_hands(self, right: HandClip, left: HandClip) -> None:
        _, a, b = np.intersect1d(right.frames, left.frames, return_indices=True)
        if not len(a):
            return
        p = right.wrist[a][:, None] + right.points[a]
        q = (left.wrist[b][:, None] + left.points[b]) * MIRROR
        between = p[:, :, None] - q[:, None]
        # 깊이는 화면 좌표보다 못 믿으므로 덜 본다.
        size = np.linalg.norm(between * [1, 0.25, 1], axis=-1)
        frame, i, j = np.unravel_index(size.argmin(), size.shape)
        gap = between[frame, i, j]
        length = np.linalg.norm(gap)
        move = gap * np.clip(1 - 1.6 * HAND_RADIUS / max(length, 1e-6), 0, 1)
        move = move * min(1, 0.12 / max(np.linalg.norm(move), 1e-6))
        right.wrist = right.wrist - move / 2
        left.wrist = left.wrist + move / 2 * MIRROR

    def _pull_to_body(self, clip: HandClip) -> float:
        """손을 뒤로 얼마나 당기면 가장 가까운 순간에 살이 닿는지. 몸 옆으로 비껴가면 0."""
        moved = 0.0
        points = clip.wrist[:, None] + clip.points
        for _ in range(12):
            gap = self.doll.body_distance(points - [0, moved, 0]).min(1) - HAND_RADIUS
            nearest = float(np.percentile(gap, 8))
            moved += nearest
            if moved > 0.35:
                return 0.0
            if abs(nearest) < 0.001:
                break
        return max(moved, 0.0)

    def push_out(self, wrist: np.ndarray, points: np.ndarray) -> np.ndarray:
        """손이 몸을 뚫은 만큼 앞으로 민다."""
        for _ in range(4):
            gap = self.doll.body_distance(wrist[:, None] + points).min(1)
            need = np.maximum(HAND_RADIUS - 0.002 - gap, 0)
            if need.max() < 0.001:
                break
            need = np.maximum(need, smooth(maximum_filter1d(need, 5), 1.5))
            wrist = wrist + need[:, None] * [0, 1, 0]
        return wrist

    # ---- 이어 붙이기와 팔 ---------------------------------------------------

    def solve_arm(self, clips: list[HandClip], count: int) -> ArmMotion:
        wrist, hand, fingers, thumb = self._join_clips(clips, count)
        rotations = self.finger_rotations(hand, fingers, thumb)
        wrist = self.push_out(wrist, self.hand_points(hand, rotations))
        clavicle, upper, fore = self._solve_elbow(wrist, hand)
        angles = wrist_angles(fore, hand)
        angles[:, 0] = _steady_roll(angles[:, 0])
        limited = smooth(np.clip(angles, *WRIST_LIMIT.T), 0.8)
        euler = Rotation.from_euler("XZY", limited, degrees=True)
        hand = fore @ euler.as_matrix()
        rotations = self.finger_rotations(hand, fingers, thumb)
        return ArmMotion(clavicle, upper, fore, hand, rotations)

    def _join_clips(self, clips: list[HandClip], count: int):
        """단어 동작을 시간 순서로 놓고 비는 곳을 부드럽게 잇는다."""
        rest = (self.rest_wrist, self.rest_hand, self.rest_fingers, np.zeros(3))
        frames, keys = [0], [rest]

        def add_rest(frame: int) -> None:
            if frames[-1] < frame < count:
                frames.append(frame)
                keys.append(rest)

        last = None
        for clip in clips:
            first = int(clip.frames[0])
            if last is None:
                add_rest(first - RAISE_FRAMES)
            elif first - last > LONG_BREAK:
                add_rest(last + RAISE_FRAMES)
                add_rest(first - RAISE_FRAMES)
            for i, frame in enumerate(clip.frames):
                frames.append(int(frame))
                keys.append(
                    (clip.wrist[i], clip.hand[i], clip.fingers[i], clip.thumb[i])
                )
            last = int(clip.frames[-1])
        if last is not None:
            add_rest(last + RAISE_FRAMES)
        add_rest(count - 1)

        at = np.array(frames)
        every = np.arange(count)
        before = np.clip(np.searchsorted(at, every, "right") - 1, 0, len(at) - 2)
        span = at[before + 1] - at[before]
        t = (every - at[before]) / span
        t = np.where(span > 1, smoothstep(t), t)
        mix = lambda v: v[before] + (v[before + 1] - v[before]) * t[:, None]
        wrist, hand, fingers, thumb = (np.array(v) for v in zip(*keys, strict=True))
        moved = np.linalg.norm(wrist[before + 1] - wrist[before], axis=1)
        path = mix(wrist)
        path[:, 1] += np.where(span > 1, np.sin(np.pi * t) * moved * 0.12, 0)
        spin = Slerp(at, Rotation.from_matrix(hand))(at[before] + t * span)
        return smooth(path, 0.8), spin.as_matrix(), mix(fingers), mix(thumb)

    def _solve_elbow(self, wrist: np.ndarray, hand: np.ndarray):
        """어깨-손목 축 둘레로 팔꿈치를 돌려 보며 손목이 덜 꺾이고 앞뒤가 이어지는 길을 고른다."""
        count = len(wrist)
        lift = smooth(smoothstep((wrist[:, 2] - 1.10) / 0.35), 2)
        clavicle = about("y", 4 - 9 * lift) @ about("z", 5 * lift)
        shoulder = self.clavicle_at + turn(clavicle, self.shoulder_offset)
        reach = wrist - shoulder
        distance = np.linalg.norm(reach, axis=1)
        a, b = self.upper_length, self.fore_length
        distance = np.clip(distance, 0.11, (a + b) * 0.997)
        toward = unit(reach)
        target = shoulder + toward * distance[:, None]

        hang = np.array([0.45, -0.30, -1.0])  # 팔꿈치가 편하게 처지는 쪽
        low = hang - toward * (toward @ hang)[:, None]
        steady = np.minimum(np.linalg.norm(low, axis=1) / 0.75, 1)
        low = unit(low)
        side = np.cross(toward, low)
        along = (a * a - b * b + distance**2) / (2 * distance)
        height = np.sqrt(np.maximum(a * a - along**2, 0))
        middle = shoulder + toward * along[:, None]

        choices = np.arange(-120, 121, 10.0)
        angle = np.radians(choices)[:, None]
        poles = low[:, None] * np.cos(angle) + side[:, None] * np.sin(angle)
        elbows = middle[:, None] + poles * height[:, None, None]
        many = lambda v: np.repeat(v[:, None], len(choices), 1)
        _, fore = _arm_rotations(many(shoulder), elbows, many(target), poles)
        bends = wrist_angles(fore, many(hand))
        over = np.maximum(bends - (WRIST_LIMIT[:, 1] - 8), 0)
        over += np.maximum(WRIST_LIMIT[:, 0] + 8 - bends, 0)
        cost = (choices / 52) ** 2 * steady[:, None] ** 2
        strain = ((over / [22, 12, 16]) ** 2).sum(-1)
        cost += strain / (1 + strain / 200)
        cost += (np.maximum(0.115 - elbows[..., 0], 0) / 0.025) ** 2
        cost += (
            np.maximum(elbows[..., 2] - shoulder[:, None, 2] + 0.03, 0) / 0.06
        ) ** 2
        for t in (0.25, 0.5, 0.75):
            gap = self.doll.body_distance(elbows * (1 - t) + many(target) * t)
            cost += (np.maximum(0.038 - gap, 0) / 0.008) ** 2

        jump = ((poles[1:, :, None] - poles[:-1, None]) ** 2).sum(-1) * 27
        path = _cheapest_path(cost, jump)
        pole = smooth(poles[np.arange(count), path], 2.5)
        pole = unit(pole - toward * (pole * toward).sum(1, keepdims=True))
        elbow = middle + pole * height[:, None]
        upper, fore = _arm_rotations(shoulder, elbow, target, pole)
        return clavicle, upper, fore


def _cheapest_path(cost: np.ndarray, jump: np.ndarray) -> np.ndarray:
    """프레임마다 후보 하나씩 골라 (후보 비용 + 앞 프레임에서 옮겨 오는 비용)의 합이 가장 작은 길.

    cost (N, 후보), jump (N-1 또는 1, 지금 후보, 앞 후보).
    """
    jump = np.broadcast_to(jump, (len(cost) - 1, *jump.shape[1:]))
    total, back = cost[0], np.zeros(cost.shape, int)
    for n in range(1, len(cost)):
        step = total + jump[n - 1]
        back[n] = step.argmin(1)
        total = cost[n] + step.min(1)
    path = [int(total.argmin())]
    for n in range(len(cost) - 1, 0, -1):
        path.append(back[n][path[-1]])
    return np.array(path[::-1])


def _steady_roll(roll: np.ndarray) -> np.ndarray:
    """아래팔 비틀림을 범위 안에서 정한다.

    범위를 넘은 각도를 그냥 자르면 180도 근처에서 양쪽 끝을 오가며 손이 한 프레임에 뒤집힌다.
    그래서 원하는 각도에 가깝고 앞뒤가 이어지는 길을 고른다.
    """
    choices = np.arange(WRIST_LIMIT[0, 0], WRIST_LIMIT[0, 1] + 1, 4)
    away = (roll[:, None] - choices + 180) % 360 - 180
    # 한 프레임에 12도까지는 자유롭게, 그보다 빠르면 크게 벌점
    jump = (np.maximum(np.abs(choices[:, None] - choices) - 12, 0) / 4) ** 2
    chosen = choices[_cheapest_path((away / 20) ** 2, jump[None])]
    # 원하는 각도가 범위 안이고 고른 값과 가까우면 계단 없는 원래 값을 쓴다.
    return np.where(np.abs(roll - chosen) < 4, roll, chosen)


def _arm_rotations(shoulder, elbow, wrist, pole) -> tuple[np.ndarray, np.ndarray]:
    first, second = unit(elbow - shoulder), unit(wrist - elbow)
    hinge = np.cross(first, second)
    straight = np.linalg.norm(hinge, axis=-1, keepdims=True) < 0.05
    hinge = np.where(straight, np.cross(first, -pole), hinge)
    return frame_from(first, hinge), frame_from(second, hinge)


def _aspect(pose: np.ndarray, world: np.ndarray) -> float:
    """화면 가로/세로 비율. mediapipe-raw 문서에 없어서 화면 좌표와 3D 좌표를 견줘 4:3과 16:9 가운데 고른다."""
    at = [*SHOULDER.values(), *ELBOW.values(), *WRIST.values(), NOSE]
    flat = (pose[:, at, :2] - pose[:, [12], :2]).reshape(-1, 2)
    solid = (world[:, at] - world[:, [12]]).reshape(-1, 3)
    fit = [
        (flat[:, i] @ solid[:, i]) / max(flat[:, i] @ flat[:, i], 1e-9) for i in (0, 1)
    ]
    return 16 / 9 if fit[0] > 1.7 * fit[1] else 4 / 3


def _sort_hands(arrays: dict, pose: np.ndarray, aspect: float) -> dict[str, list]:
    """같은 손을 두 번 찾았거나 왼손·오른손 이름이 바뀐 프레임을 바로잡는다."""
    hands = {}
    for side, name in HAND_NAME.items():
        hands[side] = [arrays[name][..., :2] * [aspect, 1], arrays[f"{name}_world"]]
    width = np.median(np.linalg.norm(pose[:, 11] - pose[:, 12], axis=1))
    other = {"R": "L", "L": "R"}

    def away(side: str, arm: str) -> np.ndarray:
        at = hands[side][0][:, 0] - pose[:, WRIST[arm]]
        return np.linalg.norm(at, axis=1) / width

    apart = np.linalg.norm(hands["R"][0] - hands["L"][0], axis=-1).mean(1) / width
    double = apart < 0.05  # 못 찾은 프레임은 NaN이라 False
    if double.any():
        nearer = away("R", "R")[double].mean() <= away("L", "L")[double].mean()
        for values in hands["L" if nearer else "R"]:
            values[double] = np.nan
    swapped = {side: away(side, side) > away(side, other[side]) + 0.12 for side in "RL"}
    before = {side: [v.copy() for v in hands[side]] for side in "RL"}
    empty = {side: np.isnan(before[side][0][:, 0, 0]) for side in "RL"}
    for side in "RL":
        for values in hands[side]:
            values[swapped[side]] = np.nan
    for side in "RL":
        move = swapped[side] & (empty[other[side]] | swapped[other[side]])
        for values, source in zip(hands[other[side]], before[side], strict=True):
            values[move] = source[move]
    return hands


def _hold_through_flips(hand: np.ndarray, limit: float = 40.0) -> np.ndarray:
    """손을 잘못 찾아 한 프레임에 손바닥이 뒤집히면 앞뒤 5프레임을 돌려 잇는다."""
    hand = hand.copy()
    for _ in range(4):
        if len(hand) < 2:
            break
        jump = angle_between(hand[1:], hand[:-1])
        worst = int(jump.argmax())
        if jump[worst] < limit:
            break
        low, high = max(worst - 5, 0), min(worst + 6, len(hand) - 1)
        between = Slerp([low, high], Rotation.from_matrix(hand[[low, high]]))
        hand[low : high + 1] = between(np.arange(low, high + 1)).as_matrix()
    return hand


class _BodyScale:
    """영상 속 사람의 어깨·얼굴 자리를 재서 화면 좌표를 인형 몸 좌표로 옮긴다 (단어마다 사람이 다를 수 있다)."""

    def __init__(self, pose: np.ndarray, world: np.ndarray):
        flat = smooth(pose * [-1, -1], 2)  # 오른손 쪽 +, 위 +
        self.middle = (flat[:, 11] + flat[:, 12]) / 2
        self.nose = flat[:, NOSE]
        mouth = flat[:, MOUTH].mean(1)[:, 1]
        eyes = flat[:, EYES].mean(1)[:, 1]
        shoulders = np.linalg.norm(flat[:, 11] - flat[:, 12], axis=1)
        self.half_shoulder = np.median(shoulders) / 2
        ears = flat[:, EARS[0], 0] - flat[:, EARS[1], 0]
        self.half_face = max(np.median(np.abs(ears)) / 2, 1e-3)
        low = np.median(self.nose[:, 1] - mouth)
        high = np.median(eyes - self.nose[:, 1])
        base = self.middle[:, 1]
        width = 2 * self.half_shoulder
        heights = [base - 1.45 * width, base, mouth - 1.15 * low, mouth]
        heights += [self.nose[:, 1], eyes, eyes + 0.75 * high, eyes + 2.6 * high]
        heights += [eyes + 2.6 * high + width]
        # 고개를 숙여 순서가 뒤집혀도 보간이 깨지지 않게 한다.
        self.heights = np.maximum.accumulate(np.stack(heights, 1), axis=1)
        self.world = world
        solid = np.linalg.norm(world[:, 11] - world[:, 12], axis=1)
        self.size = DOLL_HALF_SHOULDER / (np.median(solid) / 2) * DEPTH_SCALE

    def depth(self, joint: int) -> np.ndarray:
        """어깨보다 얼마나 앞에 있는지 (m, 인형 크기)."""
        shoulders = (self.world[:, 11, 2] + self.world[:, 12, 2]) / 2
        return -(self.world[:, joint, 2] - shoulders) * self.size

    def place(self, picture, depth, frames) -> np.ndarray:
        """화면 점 (K, 21, 2)와 깊이 (K, 21) → 인형 좌표 (K, 21, 3)."""
        x, up = -picture[..., 0], -picture[..., 1]
        heights = self.heights[frames]
        z = np.stack(
            [np.interp(u, h, DOLL_HEIGHTS) for u, h in zip(up, heights, strict=True)]
        )
        scale = (DOLL_HEIGHTS[1] - DOLL_HEIGHTS[0]) / (heights[:, 1:2] - heights[:, :1])
        below = up < heights[:, :1]
        z = np.where(below, DOLL_HEIGHTS[0] + (up - heights[:, :1]) * scale, z)
        body_x = (x - self.middle[frames, None, 0]) / self.half_shoulder
        body_x = body_x * DOLL_HALF_SHOULDER
        from_nose = (x - self.nose[frames, None, 0]) / self.half_face
        beyond = np.maximum(np.abs(from_nose) - 1, 0) * self.half_face
        face_x = np.minimum(np.abs(from_nose), 1) * DOLL_HALF_FACE
        face_x = face_x + beyond / self.half_shoulder * DOLL_HALF_SHOULDER
        face_x = face_x * np.sign(from_nose)
        t = smoothstep((z - 1.50) / 0.06)
        return np.stack([body_x * (1 - t) + face_x * t, depth, z], -1)
