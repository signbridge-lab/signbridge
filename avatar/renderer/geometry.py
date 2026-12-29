"""회전·보간 계산 모음. 배열의 앞쪽 축은 프레임이고, 회전은 3x3 행렬이다."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter1d, median_filter
from scipy.spatial.transform import Rotation


def unit(v: np.ndarray) -> np.ndarray:
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-12)


def smoothstep(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def turn(matrix: np.ndarray, vector: np.ndarray) -> np.ndarray:
    """회전 행렬(들)을 벡터(들)에 곱한다."""
    return np.einsum("...ij,...j->...i", matrix, vector)


def transpose(matrix: np.ndarray) -> np.ndarray:
    return np.swapaxes(matrix, -1, -2)


def frame_from(x: np.ndarray, normal: np.ndarray) -> np.ndarray:
    """x축이 x이고 z축이 normal에 가장 가까운 직교 좌표계."""
    x = unit(x)
    normal = unit(normal - x * (x * normal).sum(-1, keepdims=True))
    return np.stack([x, np.cross(normal, x), normal], -1)


def about(axis: str, degrees: np.ndarray) -> np.ndarray:
    """축 하나를 도는 회전. degrees의 모양을 그대로 유지한다."""
    degrees = np.asarray(degrees, float)
    flat = Rotation.from_euler(axis, degrees.reshape(-1, 1), degrees=True)
    return flat.as_matrix().reshape(degrees.shape + (3, 3))


def about_vector(vectors: np.ndarray) -> np.ndarray:
    """회전 벡터(축 x 라디안) → 행렬."""
    flat = Rotation.from_rotvec(vectors.reshape(-1, 3)).as_matrix()
    return flat.reshape(vectors.shape[:-1] + (3, 3))


def shortest_rotation(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """단위 벡터 a를 b로 보내는 가장 짧은 회전의 회전 벡터."""
    axis = np.cross(a, b)
    sine = np.linalg.norm(axis, axis=-1, keepdims=True)
    angle = np.arctan2(sine, (a * b).sum(-1, keepdims=True))
    return axis / (sine + 1e-9) * angle


def angle_between(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """두 회전 사이 각도(도)."""
    cosine = (np.einsum("...ij,...ij->...", a, b) - 1) / 2
    return np.degrees(np.arccos(np.clip(cosine, -1, 1)))


def despike(values: np.ndarray, sigma: float = 1.1) -> np.ndarray:
    """한두 프레임 튀는 값을 지우고 떨림을 줄인다. 앞뒤 프레임을 같이 보므로 늦어지지 않는다."""
    size = (5,) + (1,) * (values.ndim - 1)
    return smooth(median_filter(values, size=size, mode="nearest"), sigma)


def smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    return gaussian_filter1d(values, sigma, axis=0, mode="nearest")


def fill_missing(values: np.ndarray, known: np.ndarray) -> np.ndarray:
    """known이 False인 프레임을 앞뒤 프레임에서 직선으로 이어 채운다."""
    if known.all():
        return values.copy()
    at = np.nonzero(known)[0]
    flat = values.reshape(len(values), -1)
    every = np.arange(len(values))
    columns = [np.interp(every, at, column) for column in flat[at].T]
    return np.stack(columns, 1).reshape(values.shape)
