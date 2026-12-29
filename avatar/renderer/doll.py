"""메인 아바타(스컬타 인형) 파일을 읽고, 뼈 회전에 맞춰 겉면을 움직인다.

좌표: 인형의 오른손 쪽 +X, 정면 +Y, 위 +Z, 단위 m. 쉬는 자세는 두 팔을 옆으로 벌린 T자세다.
면은 모두 사각형으로 저장한다(`quads`). 삼각형은 그래픽 카드에 넘길 때만 나눈다.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import csr_matrix, diags, identity
from scipy.spatial.transform import Rotation

from avatar.renderer.geometry import about, smoothstep, transpose, turn, unit

ASSET = Path(__file__).resolve().parents[1] / "assets" / "doll.npz"
FINGERS = ("thumb", "index", "middle", "ring", "little")
MIRROR = np.array([-1.0, 1.0, 1.0])
MIRROR_ROTATION = np.outer(MIRROR, MIRROR)

# 팔 하나를 여러 보조 뼈로 나눠 비틀림을 고르게 편다 (한 관절에 몰리면 살이 사탕 껍질처럼 꼬인다).
UPPER_ARM_TWIST = {"armA": 0.12, "armB": 0.5, "armC": 0.95}
FOREARM_TWIST = {"foreA": 0.04, "foreB": 0.32, "foreC": 0.64, "foreD": 0.93}
ARM_DOWN_TO_SIDE = about("y", 90.0)
NECK_SHARE = 0.4  # 고개 회전 가운데 목이 나눠 맡는 몫


@dataclass
class ArmMotion:
    """한 팔의 프레임별 동작. 왼팔도 좌우를 뒤집어 오른팔 좌표로 적는다."""

    clavicle: np.ndarray  # (N, 3, 3)
    upper: np.ndarray  # (N, 3, 3)
    fore: np.ndarray  # (N, 3, 3) 아래팔 (비틀림 없이)
    hand: np.ndarray  # (N, 3, 3)
    fingers: np.ndarray  # (N, 5, 3, 3, 3) 엄지부터, 뿌리 마디부터


class Doll:
    def __init__(self, path: Path = ASSET):
        with np.load(path) as data:
            asset = {name: data[name] for name in data.files}
        self.vertices = asset["vertices"].astype(float)
        self.normals = asset["normals"].astype(float)
        self.quads = asset["quads"]
        self.quad_material = asset["quad_material"].astype(int)
        self.is_head = asset["is_head"]
        self.bones = {str(name): i for i, name in enumerate(asset["bones"])}
        self.bone_head = asset["bone_head"].astype(float)
        self.bone_tail = asset["bone_tail"].astype(float)
        self.weight_bones = asset["weight_bones"].astype(int)
        self.weights = asset["weights"].astype(float) / 65535
        self.eyes = [
            (asset[f"eye_vertices_{side}"], asset[f"eye_center_{side}"].astype(float))
            for side in "RL"
        ]
        self.shapes = self._read_shapes(asset)
        self._distance = asset["body_distance"].astype(float)
        self._distance_origin = asset["body_distance_origin"]
        # 이중 쿼터니언은 어깨를 부풀리므로 몸통 쪽은 선형으로 섞는다.
        side = np.abs(self.vertices[:, 0])
        blend = 1 - smoothstep((side - 0.22) / 0.10)
        self._linear = np.nonzero((blend > 0) & ~self.is_head)[0]
        self._linear_blend = blend[self._linear, None]
        self._web = _ThumbWeb(self, asset["web_vertices"], asset["web_strength"])

    @staticmethod
    def _read_shapes(asset: dict) -> dict[str, tuple]:
        """표정 모양 이름 → (정점 번호, 이동량, 법선 변화). 눈 감기만 세 단계로 나눠 저장돼 있다."""
        shapes = {}
        starts = asset["shape_start"]
        for i, name in enumerate(asset["shape_names"]):
            part = slice(starts[i], starts[i + 1])
            shapes[str(name)] = (
                asset["shape_vertex"][part],
                asset["shape_move"][part].astype(float),
                asset["shape_normal"][part].astype(float),
            )
        return shapes

    def triangles(self) -> tuple[np.ndarray, np.ndarray]:
        """그릴 때 쓰는 삼각형과 재질 번호. 사각형을 짧은 대각선으로 나눈다."""
        corner = self.vertices[self.quads]
        short = np.linalg.norm(corner[:, 0] - corner[:, 2], axis=1)
        long = np.linalg.norm(corner[:, 1] - corner[:, 3], axis=1)
        first = (short <= long)[:, None]
        q = self.quads
        one = np.where(first, q[:, [0, 1, 2]], q[:, [0, 1, 3]])
        two = np.where(first, q[:, [0, 2, 3]], q[:, [1, 2, 3]])
        return np.concatenate([one, two]), np.tile(self.quad_material, 2)

    def head(self, bone: str) -> np.ndarray:
        return self.bone_head[self.bones[bone]]

    def tail(self, bone: str) -> np.ndarray:
        return self.bone_tail[self.bones[bone]]

    def body_distance(self, points: np.ndarray) -> np.ndarray:
        """팔을 뺀 몸·머리 겉면까지의 거리(m). 몸속이면 음수."""
        cell = (points - self._distance_origin) / 0.01
        flat = cell.reshape(-1, 3).T
        value = map_coordinates(self._distance, flat, order=1, mode="nearest")
        # 거리표는 옆으로 32cm까지라 그 밖은 멀어진 만큼 더한다.
        beyond = np.maximum(np.abs(points[..., 0]) - 0.32, 0) * 2
        return value.reshape(points.shape[:-1]) + beyond

    def bone_transforms(
        self, right: ArmMotion, left: ArmMotion, head_turn: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """모든 뼈의 회전 (N, 뼈, 3, 3)과 뼈 머리 자리 (N, 뼈, 3). head_turn은 (숙임, 기울임, 돌림) 도."""
        count = len(right.hand)
        rotation = np.tile(np.eye(3), (count, len(self.bones), 1, 1))
        origin = np.tile(self.bone_head, (count, 1, 1))
        for side, arm in (("R", right), ("L", left)):
            for bone, turned, at in self._arm_bones(arm):
                index = self.bones[bone + side]
                flip = side == "L"
                rotation[:, index] = turned * MIRROR_ROTATION if flip else turned
                origin[:, index] = at * MIRROR if flip else at

        angles = head_turn * [-1, 1, 1]
        neck, head = self.bones["neck"], self.bones["head"]
        for bone, share in ((neck, NECK_SHARE), (head, 1.0)):
            euler = Rotation.from_euler("xyz", angles * share, degrees=True)
            rotation[:, bone] = euler.as_matrix()
        offset = self.bone_head[head] - self.bone_head[neck]
        origin[:, head] = origin[:, neck] + turn(rotation[:, neck], offset)
        return rotation, origin

    def _arm_bones(self, arm: ArmMotion):
        """오른팔 좌표에서 (뼈 이름, 회전, 자리)를 하나씩 돌려준다."""
        head = lambda bone: self.head(bone + "R")
        clavicle_at = np.tile(head("clav"), (len(arm.hand), 1))
        shoulder = clavicle_at + turn(arm.clavicle, head("armA") - head("clav"))
        elbow = shoulder + turn(arm.upper, head("foreA") - head("armA"))
        wrist = elbow + turn(arm.fore, head("hand") - head("foreA"))
        yield "clav", arm.clavicle, clavicle_at

        # 위팔 회전 = 팔을 내린 자세에서 가장 짧은 회전 · 축 둘레 비틀림
        along = arm.upper[:, :, 0]
        down = np.array([0, 0, -1.0])
        axis = np.cross(down, along)
        sine = np.linalg.norm(axis, axis=1, keepdims=True)
        swing = Rotation.from_rotvec(
            axis / (sine + 1e-9) * np.arctan2(sine, -along[:, 2:])
        ).as_matrix()
        rest = transpose(swing) @ arm.upper @ ARM_DOWN_TO_SIDE.T
        twist = np.degrees(np.unwrap(np.arctan2(rest[:, 1, 0], rest[:, 0, 0])))
        for bone, share in UPPER_ARM_TWIST.items():
            yield bone, swing @ about("z", twist * share) @ ARM_DOWN_TO_SIDE, shoulder

        roll = wrist_angles(arm.fore, arm.hand)[:, 0]
        for bone, share in FOREARM_TWIST.items():
            yield bone, arm.fore @ about("x", roll * share), elbow

        yield "hand", arm.hand, wrist
        for f, name in enumerate(FINGERS):
            at = wrist + turn(arm.hand, head(f"{name}1") - head("hand"))
            if name == "thumb":  # 엄지 두덩은 손과 엄지 뿌리의 중간만큼만 돈다
                local = Rotation.from_matrix(
                    transpose(arm.hand) @ arm.fingers[:, f, 0]
                ).as_rotvec()
                half = Rotation.from_rotvec(local * 0.5).as_matrix()
                yield "thenar", arm.hand @ half, at
            for k in range(3):
                bone = f"{name}{k + 1}"
                yield bone, arm.fingers[:, f, k], at
                length = self.tail(bone + "R") - head(bone)
                at = at + turn(arm.fingers[:, f, k], length)

    def face(
        self, shapes: dict[str, float], gaze: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """표정 값(0~1)과 눈길(좌우, 위아래 도)을 쉬는 자세의 정점·법선에 입힌다."""
        vertices, normals = self.vertices.copy(), self.normals.copy()
        for name, amount in shapes.items():
            for stored, weight in _shape_steps(name, amount):
                index, move, tilt = self.shapes[stored]
                vertices[index] += move * weight
                normals[index] += tilt * weight
        look = about("z", -gaze[0]) @ about("x", gaze[1])
        for index, center in self.eyes:
            vertices[index] = center + (self.vertices[index] - center) @ look.T
            normals[index] = self.normals[index] @ look.T
        return vertices, normals

    def skin(
        self,
        rotation: np.ndarray,
        origin: np.ndarray,
        vertices: np.ndarray,
        normals: np.ndarray,
    ) -> tuple[np.ndarray, np.ndarray]:
        """한 프레임: 뼈 회전·자리 → 겉면 정점과 법선 (이중 쿼터니언)."""
        shift = origin - turn(rotation, self.bone_head)
        quat = Rotation.from_matrix(rotation).as_quat()
        v, w = quat[:, :3], quat[:, 3:]
        dual = np.concatenate(
            [
                0.5 * (w * shift + np.cross(shift, v)),
                -0.5 * (shift * v).sum(1, keepdims=True),
            ],
            1,
        )
        index, weight = self.weight_bones, self.weights
        picked = quat[index]
        same_side = np.einsum("vjk,vk->vj", picked, picked[:, 0]) >= 0
        signed = np.where(same_side, weight, -weight)[:, None]
        real = (signed @ picked)[:, 0]
        moved = (signed @ dual[index])[:, 0]
        size = np.linalg.norm(real, axis=1, keepdims=True)
        real, moved = real / size, moved / size
        qv, qw = real[:, :3], real[:, 3:]
        spin = lambda p: p + 2 * np.cross(qv, np.cross(qv, p) + qw * p)
        slide = 2 * (qw * moved[:, :3] - moved[:, 3:] * qv + np.cross(qv, moved[:, :3]))
        out, facing = spin(vertices) + slide, spin(normals)

        near = self._linear
        mixed = np.einsum("vj,vjab->vab", weight[near], rotation[index[near]])
        moved_near = np.einsum("vj,vja->va", weight[near], shift[index[near]])
        linear = turn(mixed, vertices[near]) + moved_near
        out[near] += self._linear_blend * (linear - out[near])
        facing[near] += self._linear_blend * (turn(mixed, normals[near]) - facing[near])
        self._web(out, facing)
        return out, facing


def wrist_angles(fore: np.ndarray, hand: np.ndarray) -> np.ndarray:
    """아래팔에서 본 손의 각도(도): 아래팔 비틀림, 손목 옆 꺾임, 손목 굽힘."""
    relative = transpose(fore) @ hand
    flat = Rotation.from_matrix(relative.reshape(-1, 3, 3))
    return flat.as_euler("XZY", degrees=True).reshape(relative.shape[:-2] + (3,))


def _shape_steps(name: str, amount: float):
    """눈꺼풀은 눈알을 감싸며 내려와서 직선으로 섞으면 눈알을 뚫는다. 33·66·100% 모양 사이를 잇는다."""
    if not name.startswith("blink"):
        return [(name, amount)]
    steps = [(0.0, None), (0.33, "@33"), (0.66, "@66"), (1.0, "@100")]
    for (low, before), (high, after) in pairwise(steps):
        if amount <= high or high == 1.0:
            t = (min(amount, 1.0) - low) / (high - low)
            result = [(name + after, t)]
            return result + ([(name + before, 1 - t)] if before else [])
    return []


class _ThumbWeb:
    """엄지와 검지 사이 살: 손을 쥘 때 톱니처럼 접히지 않게 겉면을 편 뒤 원래 볼록함만 되돌린다."""

    PASSES, RATE = 24, 0.6

    def __init__(self, doll: Doll, vertices: np.ndarray, strength: np.ndarray):
        triangles, _ = doll.triangles()
        edges = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]]])
        edges = np.concatenate([edges, triangles[:, [2, 0]]])
        edges = np.concatenate([edges, edges[:, ::-1]])
        touching = edges[np.isin(edges[:, 0], vertices)]
        used = np.unique(np.concatenate([vertices, touching[:, 1]]))
        place = np.full(len(doll.vertices), -1)
        place[used] = np.arange(len(used))
        count = len(used)

        row, column = place[touching].T
        link = csr_matrix((np.ones(len(row)), (row, column)), shape=(count, count))
        link.data[:] = 1
        degree = np.asarray(link.sum(1)).ravel()
        average = diags(1 / np.maximum(degree, 1)) @ link
        step = identity(count) + self.RATE * (average - diags((degree > 0) * 1.0))
        flatten = identity(count, format="csr")
        for _ in range(self.PASSES):
            flatten = (step @ flatten).tocsr()

        self.used, self.flatten = used, flatten
        self.target, self.own = vertices, place[vertices]
        self.strength = strength[:, None]
        inside = triangles[np.isin(triangles, used).all(1)]
        self.faces = place[inside]
        corners = self.faces.T.ravel()
        face_of = np.tile(np.arange(len(inside)), 3)
        self.gather = csr_matrix(
            (np.ones(len(corners)), (corners, face_of)), shape=(count, len(inside))
        )
        # 정점마다 방향을 정해 줄 이웃 하나 (가장 먼 이웃)
        rest = doll.vertices[used]
        far = np.linalg.norm(rest[row] - rest[column], axis=1)
        neighbor = np.zeros(count, int)
        order = np.argsort(far, kind="stable")
        neighbor[row[order]] = column[order]
        self.neighbor = neighbor[self.own]
        flat = flatten @ rest
        bulge = rest[self.own] - flat[self.own]
        self.bulge = turn(transpose(self._frames(flat)), bulge)

    def _normals(self, points: np.ndarray) -> np.ndarray:
        a, b, c = (points[self.faces[:, i]] for i in range(3))
        return unit(self.gather @ np.cross(b - a, c - a))

    def _frames(self, points: np.ndarray) -> np.ndarray:
        toward = points[self.neighbor] - points[self.own]
        return frame_columns(toward, self._normals(points)[self.own])

    def __call__(self, vertices: np.ndarray, normals: np.ndarray) -> None:
        flat = self.flatten @ vertices[self.used]
        wanted = flat[self.own] + turn(self._frames(flat), self.bulge)
        at = self.target
        vertices[at] += self.strength * (wanted - vertices[at])
        fresh = self._normals(vertices[self.used])[self.own]
        blend = unit(normals[at]) * (1 - self.strength) + fresh * self.strength
        normals[at] = unit(blend)


def frame_columns(toward: np.ndarray, normal: np.ndarray) -> np.ndarray:
    tangent = unit(toward - normal * (toward * normal).sum(1, keepdims=True))
    return np.stack([tangent, np.cross(normal, tangent), normal], -1)
