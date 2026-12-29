"""[시험용] 같은 단어의 다른 영상을 참고해 모션 DB 영상의 빈 손을 메운다.

`motion/data/fill_gaps.py`(직선 규칙)는 앞뒤에 손이 있는 9프레임 이하 끊김만 메운다. 이 시험은 그보다 긴
끊김, 한쪽 끝만 있는 끊김, 잘못 잡힌 손까지 다뤄 본 것이다. 클립을 만들 때(`motion/worker/build_pack.py`)는
쓰지 않는다. 배경·결과·한계는 같은 폴더의 README.md에 있다.

하는 일 (모션 DB 영상 하나 = base, 같은 단어의 학습용 영상들 = reference)
1. 잘못 잡힌 손을 지운다: 반대쪽 손 위에 그려진 손(wrong), 한 손이 두 번 그려진 것(dup),
   크기가 이상하거나 자기 몸 손목에서 너무 먼 손(odd).
2. 지운 손을 다시 본다(v2): 몸 손목이 가려지거나 번져 틀린 프레임이 있어서, 손이 앞뒤 프레임과
   자연스럽게 이어지면 되살린다.
3. 같은 영상을 손 주변만 확대해 다시 추출한 결과(crop)가 있으면 빈 프레임에 쓴다.
4. reference 영상들을 base에 시간 맞춤(DTW)하고, 잘 맞는 것 TOP개를 고른다.
5. 끊김을 메운다. 짧은 끊김(9프레임 이하)은 앞뒤를 잇고(line), 긴 끊김(ref_long)과 한쪽 끝만 있는
   끊김(ref_open)은 손 모양을 reference에서 가져온다. 손 위치는 base의 몸 손목을 따라간다.
6. 단어 내내 거의 안 잡히고 reference에서도 안 쓰는 손은 "안 쓰는 손"으로 보고 팔을 내린 자세로 둔다.
7. 팔 끝(몸 손목과 몸 모델의 손 점 3개)을 손의 손목 자리로 옮긴다(v2).

사용법 (레포 루트에서, 데이터 폴더는 레포 밖):
    python motion/experiments/ref_fill/ref_fill.py \
        --keypoints C:/signbridge-data/keypoints/all100 \
        --crop C:/signbridge-data/keypoints/motion_db_handcrop \
        --motion-segments C:/signbridge-data/manifests/motion_db_segments.csv \
        --ref-segments C:/signbridge-data/manifests/train_eval_segments.csv \
        --out C:/signbridge-data/review/ref_fill/report.csv

`--save 폴더`를 주면 단어별 결과(메운 손, 고친 몸 좌표, 프레임별 방법)를 npz로 저장한다.
scipy가 필요하다(`pip install scipy`). 결과는 ASL Citizen에서 나온 값이라 레포에 올리지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial.transform import Rotation, Slerp

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "data"))
import fill_gaps as fg
import trim_segments as ts

# 데이터 위치. 실행할 때 configure()로 채운다 (명령줄에서는 main이 채운다).
KP: list[Path] = []  # 키포인트 폴더들 (<단어>/<dataset>_<video_id>.parquet)
CROP: list[
    Path
] = []  # 같은 영상을 손 주변만 확대해 다시 추출한 키포인트 폴더들 (없어도 된다)
SEGMENT_FILES: dict[str, Path] = {}  # {"motion_db": 구간 CSV, "train_eval": 구간 CSV}

SIDES = fg.SIDES
WRIST = fg.POSE_WRIST
ELBOW = {"left": 13, "right": 14}
SHOULDER = {"left": 11, "right": 12}
ARM_POINTS = {"left": [13, 15, 17, 19, 21], "right": [14, 16, 18, 20, 22]}
POSE_HAND = {"left": [15, 17, 19, 21], "right": [16, 18, 20, 22]}
OTHER = {"left": "right", "right": "left"}
PARENT = [-1, 0, 1, 2, 3, 0, 5, 6, 7, 0, 9, 10, 11, 0, 13, 14, 15, 0, 17, 18, 19]

# 아래 길이는 모두 "손바닥 길이(손목~가운뎃손가락 뿌리)의 몇 배"다.
# 두 손의 점 21개가 평균 이만큼보다 가까우면 한 손이 두 번 그려진 것으로 본다.
# (모션 DB에서 잰 값: 겹쳐 그려진 손은 0.37까지, 실제로 맞댄 손은 0.45부터)
DUP = 0.4
SMALL, BIG = (
    0.4,
    1.7,
)  # 그 영상의 보통 손 크기보다 이만큼 작거나 크면 제대로 잡힌 손이 아니다
FAR = 1.5  # 자기 몸 손목에서 이만큼 넘게 떨어진 손도 마찬가지
# 확대해서 다시 잡은 손은 자기 몸 손목에서 이 거리 안이고 크기가 이 범위일 때만 쓴다
CROP_NEAR, CROP_SIZE = 0.8, (0.6, 1.5)
TOP = 10  # 단어마다 남기는 reference 영상 수
USE = 5  # 끊김 하나를 메울 때 섞는 reference 영상 수
FADE = 8  # 한쪽 끝에만 맞춘 보정이 사라지는 프레임 수
# 앞뒤를 직선으로 잇는 끊김의 최대 길이(프레임). 시험할 때 fill_gaps.py가 쓰던 기준이다.
# fill_gaps.py는 그 뒤 시간 기준(MAX_GAP_MS)으로 바꿨다. 모션 DB 영상 100개에서는 두 기준의 결과가 같다.
MAX_GAP = 9
VOTE = 0.5  # 긴 끊김·열린 끊김은 reference의 이 비율 이상이 손을 들고 있을 때만 메운다
UNUSED_VALID = 0.1  # 구간에서 손이 잡힌 비율이 이보다 낮고
UNUSED_VOTE = 0.3  # reference에서 손을 든 비율도 이보다 낮으면 "안 쓰는 손"
USE_CROP = True

# 시험하면서 켜고 끈 선택지. 아래 값이 가리고 되살리는 시험에서 가장 나았던 조합이다.
LONG_SINGLE = False  # 긴 끊김·열린 끊김을 가장 잘 맞는 reference 하나로만 메운다
BONES = True  # 섞은 손 모양의 뼈 길이를 원래 길이로 되돌린다
ROT = True  # 손의 방향은 회전으로, 손가락은 손바닥 기준 좌표에서 섞는다
REF_SHORT = False  # 짧은 끊김에도 reference를 쓴다 (직선과 차이가 없어 끔)

# v2: 몸 손목을 믿기 어려운 곳에서는 손 자신의 흐름으로 판단한다
HANDBASE = True
STEP = 0.7  # 한 프레임에 이만큼 이하로 움직인 손은 자기 흐름을 이어 가는 것으로 본다
REACH = 2  # 흐름을 찾아볼 앞뒤 프레임 수
MARGIN = (
    0.3  # 겹친 손을 넘겨받으려면 상대 쪽 흐름보다 이만큼(프레임당) 더 가까워야 한다
)
SHAPE = 0.8  # 흐름으로 받아들이는 확대 검출은 가까운 확실한 검출과 모양 차이가 이 안이어야 한다
SHAPE_REACH = 6  # 그 확실한 검출을 찾아볼 프레임 수
CARRY = 5  # 손과 몸 손목의 차이를 마지막 검출에서 이 프레임 수까지 이어 쓴다

_seg = None


def configure(keypoints, motion_segments, ref_segments, crop=()):
    """데이터 위치를 정한다. keypoints·crop은 폴더 목록, 나머지는 trim_segments.py가 쓴 구간 CSV."""
    global _seg
    KP[:] = [Path(p) for p in keypoints]
    CROP[:] = [Path(p) for p in crop]
    SEGMENT_FILES.clear()
    SEGMENT_FILES.update(motion_db=Path(motion_segments), train_eval=Path(ref_segments))
    _seg = None


def segments():
    """두 구간 CSV를 role 열을 붙여 한 표로 읽는다."""
    global _seg
    if _seg is None:
        parts = [
            pd.read_csv(path, dtype={"video_id": str}).assign(role=role)
            for role, path in SEGMENT_FILES.items()
        ]
        _seg = pd.concat(parts, ignore_index=True)
        _seg = _seg[_seg["start_frame"].notna()]
    return _seg


def unit_shape(hands, size):
    """손목이 원점이고 손바닥 길이가 1인 손 모양. hands: (n, 21, 3) 화면 비율 좌표."""
    v = hands * np.array([size[0], size[1], size[0]])
    v = v - v[:, :1]
    return v / np.linalg.norm(v[:, 9], axis=1)[:, None, None]


def hand_size(hands, size):
    """손목에서 네 손가락 뿌리까지 3D 거리의 평균 (픽셀)."""
    h = hands * np.array([size[0], size[1], size[0]])
    return np.linalg.norm(h[:, [5, 9, 13, 17]] - h[:, [0]], axis=2).mean(axis=1)


def drop_wrong(hands, P, size, typical=None):
    """잘못 잡힌 손 프레임을 NaN으로 바꾼다. hands: {손: (n, 21, 3) 화면 비율 좌표}, P: 몸 좌표(픽셀).

    돌려주는 값: 세 종류의 {손: 표시} — wrong(반대쪽 손 위에 그려짐), dup(한 손이 두 번 그려짐),
    odd(너무 작거나 크거나 자기 몸 손목에서 너무 멂) — 와 (보통 손 크기, 손바닥 길이).
    """
    n = len(P)
    flat = {s: hands[s].reshape(n, 63) for s in SIDES}
    wr = {s: P[:, WRIST[s]] / size for s in SIDES}
    wrong = fg.misplaced(flat, wr, size[0], size[1])
    px = {s: hands[s][:, :, :2] * size for s in SIDES}
    dup = {s: np.zeros(n, bool) for s in SIDES}
    odd = {s: np.zeros(n, bool) for s in SIDES}
    if typical is None:
        palms = np.concatenate(
            [np.hypot(*(px[s][:, 9] - px[s][:, 0]).T) for s in SIDES]
        )
        sizes = np.concatenate([hand_size(hands[s], size) for s in SIDES])
        if np.isnan(palms).all():
            return wrong, dup, odd, None
        typical = (np.nanmedian(sizes), np.nanmedian(palms))
    big, palm = typical
    with np.errstate(invalid="ignore"):
        inter = (
            np.nanmean(np.hypot(*(px["left"] - px["right"]).transpose(2, 0, 1)), axis=1)
            / palm
        )
        same = inter < DUP
        own = {s: np.hypot(*(px[s][:, 0] - P[:, WRIST[s]]).T) for s in SIDES}
        # 같은 자리에 겹친 두 손 중 자기 몸 손목에서 더 먼 쪽이 복사본이다
        dup["left"] = (
            same & ~wrong["left"] & ~wrong["right"] & (own["left"] > own["right"])
        )
        dup["right"] = same & ~wrong["left"] & ~wrong["right"] & ~dup["left"]
        for s in SIDES:
            ratio = hand_size(hands[s], size) / big
            odd[s] = (
                ((ratio < SMALL) | (ratio > BIG) | (own[s] > FAR * palm))
                & ~wrong[s]
                & ~dup[s]
            )
    for s in SIDES:
        hands[s][wrong[s] | dup[s] | odd[s]] = np.nan
    return wrong, dup, odd, typical


def _kept(hands, s):
    return ~np.isnan(hands[s][:, 0, 0])


def rescue(raw, hands, wrong, dup, odd, P, size, typical):
    """지운 손을 몸 손목이 아니라 손 자신의 흐름으로 다시 본다(팔이 가려지거나 번지면 몸 손목이 틀린다).

    hands와 표시들을 그 자리에서 고친다. 돌려주는 값: ({손: 되살림}, {손: 대신 지움}).
    """
    n = len(P)
    back = {s: np.zeros(n, bool) for s in SIDES}
    swap = {s: np.zeros(n, bool) for s in SIDES}
    if typical is None:
        return back, swap
    big, palm = typical
    px = {s: raw[s][:, :, :2] * size for s in SIDES}
    cen = {s: px[s].mean(axis=1) for s in SIDES}
    with np.errstate(invalid="ignore"):
        inter = (
            np.nanmean(np.hypot(*(px["left"] - px["right"]).transpose(2, 0, 1)), axis=1)
            / palm
        )
        contested = inter < DUP
        sized = {}
        for s in SIDES:
            ratio = hand_size(raw[s], size) / big
            sized[s] = (ratio >= SMALL) & (ratio <= BIG)

    def near_track(s, e, frames):
        """e 프레임의 겹친 자리와 이 손의 확실한 검출을 잇는 가장 느린 속도 (프레임당 손바닥 길이)."""
        best = np.inf
        k = _kept(hands, s)
        spot = np.nanmean([cen["left"][e], cen["right"][e]], axis=0)
        for j in frames:
            if 0 <= j < n and k[j] and not contested[j]:
                best = min(best, np.hypot(*(spot - cen[s][j])) / palm / abs(j - e))
        return best

    # 1) 한 손이 두 번 그려진 곳: 자기 흐름이 그 자리로 이어지는 쪽이 그 손을 갖는다
    for f, l, _ in fg.runs(contested):
        gone = {s: (wrong[s] | dup[s])[f : l + 1] for s in SIDES}
        for x in SIDES:
            y = OTHER[x]
            if not gone[x].any() or gone[y].any():
                continue
            around = [f - k for k in range(1, REACH + 1)] + [
                l + k for k in range(1, REACH + 1)
            ]
            dx = min(near_track(x, f, around[:REACH]), near_track(x, l, around[REACH:]))
            dy = min(near_track(y, f, around[:REACH]), near_track(y, l, around[REACH:]))
            if dx <= STEP and dx + MARGIN < dy:
                idx = np.arange(f, l + 1)[gone[x] & sized[x][f : l + 1]]
                hands[x][idx] = raw[x][idx]
                hands[y][idx] = np.nan
                wrong[x][idx] = dup[x][idx] = False
                dup[y][idx] = True
                back[x][idx] = swap[y][idx] = True
    # 2) 몸 손목과 멀어도 자기 흐름을 그대로 이어 가는 손은 되살린다
    changed = True
    while changed:
        changed = False
        for s in SIDES:
            k = _kept(hands, s)
            cand = (
                (wrong[s] | odd[s])
                & ~contested
                & sized[s]
                & ~np.isnan(raw[s][:, 0, 0])
                & ~k
            )
            for i in np.flatnonzero(cand):
                if wrong[s][i]:
                    # (해 보고 뺌: 몸 손목이 흐릴 때 이것도 되살리면 GROW 왼손 47처럼 진짜 오검출이 돌아온다)
                    continue
                for j in (i - 1, i + 1, i - 2, i + 2):
                    if (
                        0 <= j < n
                        and k[j]
                        and not contested[j]
                        and np.hypot(*(cen[s][i] - cen[s][j])) / palm
                        <= STEP * abs(i - j)
                    ):
                        hands[s][i] = raw[s][i]
                        wrong[s][i] = odd[s][i] = False
                        back[s][i] = True
                        k[i] = True
                        changed = True
                        break
    return back, swap


def expected_wrist(hands, P, size, s):
    """손의 손목이 있어야 할 자리: 몸 손목 + 가까운 검출에서 이어 온 (손 손목 - 몸 손목) 차이."""
    n = len(P)
    off = hands[s][:, 0, :2] * size - P[:, WRIST[s]]
    have = np.flatnonzero(~np.isnan(off[:, 0]))
    out = np.full((n, 2), np.nan)
    if not len(have):
        return out
    idx = np.arange(n)
    for c in range(2):
        out[:, c] = np.interp(idx, have, off[have, c])
    far = np.abs(idx[:, None] - have[None, :]).min(axis=1) > CARRY
    out[far] = np.nan
    return P[:, WRIST[s]] + out


def add_crop(row, hands, P, size, n, typical):
    """손이 빈 프레임에, 같은 영상을 확대해 다시 잡은 손이 믿을 만하면 쓴다."""
    used = {s: np.zeros(n, bool) for s in SIDES}
    path = (
        ts.find_keypoints(CROP, row.gloss, row.dataset, row.video_id) if CROP else None
    )
    if path is None:
        return used
    c = pd.read_parquet(path, columns=["left_hand", "right_hand"])
    if len(c) != n:
        return used
    extra = {s: fg.to_array(c[f"{s}_hand"], 63).reshape(n, 21, 3) for s in SIDES}
    if typical is None:
        return used
    extra_raw = {s: extra[s].copy() for s in SIDES}
    drop_wrong(extra, P, size, typical)  # 확대 검출도 같은 검사를 통과해야 한다
    for s in SIDES:
        with np.errstate(invalid="ignore"):
            near = (
                np.hypot(*(extra[s][:, 0, :2] * size - P[:, WRIST[s]]).T)
                <= CROP_NEAR * typical[1]
            )
            ratio = hand_size(extra[s], size) / typical[0]
            fits = (ratio >= CROP_SIZE[0]) & (ratio <= CROP_SIZE[1])
            near &= fits
        take = np.isnan(hands[s][:, 0, 0]) & ~np.isnan(extra[s][:, 0, 0]) & near
        if HANDBASE:
            # 몸 손목이 다른 곳에 있어도, 이 손의 흐름이 예상하는 자리에 있는 확대 검출은 받아들인다
            exp = expected_wrist(hands, P, size, s)
            with np.errstate(invalid="ignore"):
                ratio2 = hand_size(extra_raw[s], size) / typical[0]
                on_track = (
                    np.hypot(*(extra_raw[s][:, 0, :2] * size - exp).T)
                    <= CROP_NEAR * typical[1]
                )
                on_track &= (ratio2 >= CROP_SIZE[0]) & (ratio2 <= CROP_SIZE[1])
                px_o = hands[OTHER[s]][:, :, :2] * size
                inter = (
                    np.nanmean(
                        np.hypot(
                            *(extra_raw[s][:, :, :2] * size - px_o).transpose(2, 0, 1)
                        ),
                        axis=1,
                    )
                    / typical[1]
                )
                on_track &= ~(inter < DUP)
                # 단, 모양이 몇 프레임 안의 확실한 검출과 비슷할 때만 (번진 프레임은 엉터리 모양이 나온다)
                cand, solid = unit_shape(extra_raw[s], size), unit_shape(hands[s], size)
                have = np.flatnonzero(~np.isnan(solid[:, 0, 0]))
                for i in np.flatnonzero(on_track):
                    near_i = have[np.abs(have - i) <= SHAPE_REACH]
                    if (
                        not len(near_i)
                        or np.linalg.norm(cand[i][None] - solid[near_i], axis=2)
                        .mean(axis=1)
                        .min()
                        > SHAPE
                    ):
                        on_track[i] = False
            more = (
                np.isnan(hands[s][:, 0, 0])
                & ~np.isnan(extra_raw[s][:, 0, 0])
                & on_track
                & ~take
            )
            if more.any():
                hands[s][more] = extra_raw[s][more]
                used[s] |= more
        if not take.any():
            continue
        trial = {
            s: np.where(take[:, None, None], extra[s], hands[s]),
            OTHER[s]: hands[OTHER[s]].copy(),
        }
        w2, d2, o2, _ = drop_wrong(
            trial, P, size, typical
        )  # 남겨 둔 반대쪽 손 위에 있으면 안 된다
        take &= ~(w2[s] | d2[s] | o2[s] | w2[OTHER[s]] | d2[OTHER[s]])
        hands[s][take] = extra[s][take]
        used[s] = used[s] | take
    return used


def bone_lengths(R):
    """R: (..., 21, 3) 손목 기준 좌표. 각 점에서 끝나는 뼈의 길이 (..., 21)를 돌려준다."""
    return np.linalg.norm(R - R[..., PARENT, :], axis=-1)


def keep_bones(shape, lengths):
    """두 손 모양을 섞으면 손가락이 짧아진다. 뼈의 방향은 두고 길이만 주어진 값으로 되돌린다."""
    out = np.zeros_like(shape)
    for i in range(1, 21):
        d = shape[:, i] - shape[:, PARENT[i]]
        norm = np.linalg.norm(d, axis=1, keepdims=True)
        unit = np.divide(d, norm, out=np.zeros_like(d), where=norm > 1e-6)
        out[:, i] = out[:, PARENT[i]] + unit * lengths[:, i : i + 1]
    return out


def prep(row, prefill=False, use_crop=False):
    """영상 하나를 읽어 자기 몸 기준 값으로 바꾼다. row: segments()의 한 줄."""
    d = pd.read_parquet(
        ts.find_keypoints(KP, row.gloss, row.dataset, row.video_id),
        columns=fg.KEYPOINT_COLUMNS + ["frame"],
    )
    n = len(d)
    w, h = float(d["width"].iloc[0]), float(d["height"].iloc[0])
    size = np.array([w, h])
    a, b = int(row.start_frame), int(row.end_frame)
    pose = fg.to_array(d["pose"], 132).reshape(n, 33, 4)
    P = pose[:, :, :2] * size
    raw = {s: fg.to_array(d[f"{s}_hand"], 63).reshape(n, 21, 3) for s in SIDES}
    hands = {s: raw[s].copy() for s in SIDES}
    wrong, dup, odd, typical = drop_wrong(hands, P, size)
    back = swap = {s: np.zeros(n, bool) for s in SIDES}
    if HANDBASE:
        back, swap = rescue(raw, hands, wrong, dup, odd, P, size, typical)
    time_ms = d["time_ms"].to_numpy(float)
    crop = {s: np.zeros(n, bool) for s in SIDES}
    if use_crop:
        crop = add_crop(row, hands, P, size, n, typical)
    if prefill:
        for s in SIDES:
            filled, _ = fg.fill_hand(
                hands[s].reshape(n, 63), time_ms, pose[:, WRIST[s], :2]
            )
            hands[s] = filled.reshape(n, 21, 3)
    sl = slice(a, b + 1)
    mid = (P[:, 11] + P[:, 12]) / 2
    origin = np.nanmedian(mid[sl], axis=0)
    sw = np.nanmedian(np.hypot(*(P[sl, 11] - P[sl, 12]).T))
    drop = ts.wrist_drop(d["pose"], w, h)
    v = {
        "row": row,
        "d": d,
        "n": n,
        "w": w,
        "h": h,
        "size": size,
        "a": a,
        "b": b,
        "pose": pose,
        "P": P,
        "raw": raw,
        "hands": hands,
        "wrong": wrong,
        "dup": dup,
        "time_ms": time_ms,
        "origin": origin,
        "sw": sw,
        "crop": crop,
        "odd": odd,
        "back": back,
        "swap": swap,
    }
    scale3 = np.array([w, h, w])
    hpx = {s: hands[s] * scale3 for s in SIDES}
    palms = np.concatenate(
        [np.linalg.norm(hpx[s][:, 9] - hpx[s][:, 0], axis=1) for s in SIDES]
    )
    v["hs"] = np.nanmedian(palms) if not np.isnan(palms).all() else np.nan
    palm2 = np.concatenate(
        [np.hypot(*(hpx[s][:, 9, :2] - hpx[s][:, 0, :2]).T) for s in SIDES]
    )
    v["palm2"] = np.nanmedian(palm2) if not np.isnan(palm2).all() else np.nan
    v["wn"], v["raised"], v["R"], v["O"], v["valid"] = {}, {}, {}, {}, {}
    for k, s in enumerate(SIDES):
        v["wn"][s] = (P[:, WRIST[s]] - origin) / sw
        with np.errstate(invalid="ignore"):
            v["raised"][s] = drop[:, k] < ts.DROP_RATIO
        v["R"][s] = (hpx[s] - hpx[s][:, :1]) / v["hs"]
        v["O"][s] = (hpx[s][:, 0, :2] - P[:, WRIST[s]]) / sw
        v["valid"][s] = ~np.isnan(hands[s][:, 0, 0])
    return v


def mirrored(v):
    """같은 영상을 거울에 비춘 것(왼손잡이 수어자용): 좌우 손이 바뀌고 x가 뒤집힌다."""
    m = dict(v)
    flip2, flip3 = np.array([-1.0, 1.0]), np.array([-1.0, 1.0, 1.0])
    for key, f in (("wn", flip2), ("R", flip3), ("O", flip2)):
        m[key] = {s: v[key][OTHER[s]] * f for s in SIDES}
    for key in ("raised", "valid"):
        m[key] = {s: v[key][OTHER[s]] for s in SIDES}
    return m


def features(v):
    """구간 프레임마다 어깨 기준 두 몸 손목 위치. 낮거나 먼 손목은 잘라 낸다(쉬는 자세는 다 비슷해서)."""
    out = []
    for s in SIDES:
        x = v["wn"][s][v["a"] : v["b"] + 1].copy()
        x[:, 0] = np.clip(x[:, 0], -1.5, 1.5)
        x[:, 1] = np.clip(x[:, 1], -2.5, 1.3)
        out.append(x)
    f = np.hstack(out)
    f = pd.DataFrame(f).interpolate(limit_direction="both").to_numpy()
    return np.nan_to_num(f)


def dtw(x, y):
    """시간 맞춤(DTW). 돌려주는 값: (가장 좋은 경로의 평균 비용, x 프레임마다 짝이 되는 y 프레임)."""
    nx, ny = len(x), len(y)
    dist = np.linalg.norm(x[:, None, :] - y[None, :, :], axis=2)
    acc = np.full((nx + 1, ny + 1), np.inf)
    acc[0, 0] = 0
    for i in range(1, nx + 1):
        for j in range(1, ny + 1):
            acc[i, j] = dist[i - 1, j - 1] + min(
                acc[i - 1, j - 1], acc[i - 1, j], acc[i, j - 1]
            )
    i, j, steps = nx, ny, 0
    match = [[] for _ in range(nx)]
    while i > 0 and j > 0:
        match[i - 1].append(j - 1)
        steps += 1
        k = int(np.argmin([acc[i - 1, j - 1], acc[i - 1, j], acc[i, j - 1]]))
        if k == 0:
            i, j = i - 1, j - 1
        elif k == 1:
            i -= 1
        else:
            j -= 1
    return acc[nx, ny] / max(steps, 1), np.array([int(np.median(m)) for m in match])


def align(base, ref):
    """reference 하나를 base에 맞춘다(그대로와 거울 중 잘 맞는 쪽). map(base 프레임 → ref 프레임)을 붙인다."""
    fb = features(base)
    best = None
    for cand, flag in ((ref, False), (mirrored(ref), True)):
        cost, idx = dtw(fb, features(cand))
        if best is None or cost < best[0]:
            best = (cost, idx, cand, flag)
    cost, idx, cand, flag = best
    r = dict(cand)
    r["cost"], r["mirror"] = cost, flag
    m = np.empty(base["n"], int)
    seg = np.arange(base["a"], base["b"] + 1)
    m[seg] = ref["a"] + idx
    m[: base["a"]] = m[base["a"]]
    m[base["b"] + 1 :] = m[base["b"]]
    r["map"] = m
    # 둘 다 손이 잡힌 프레임에서 손 모양이 얼마나 비슷한지
    costs = []
    for s in SIDES:
        ok = base["valid"][s][seg] & r["valid"][s][m[seg]]
        if ok.any():
            diff = base["R"][s][seg][ok] - r["R"][s][m[seg]][ok]
            costs.append(np.linalg.norm(diff, axis=2).mean())
    r["shape"] = float(np.mean(costs)) if costs else np.nan
    return r


def load_word(gloss):
    """단어의 모션 DB 영상(base)과, base에 시간 맞춤한 학습용 영상들(reference)을 읽는다."""
    seg = segments()
    rows = seg[seg.gloss == gloss]
    base = prep(rows[rows.role == "motion_db"].iloc[0], use_crop=USE_CROP)
    refs = []
    for row in rows[rows.role == "train_eval"].itertuples():
        if ts.find_keypoints(KP, row.gloss, row.dataset, row.video_id) is None:
            continue
        v = prep(row, prefill=True)
        if np.isnan(v["hs"]) or np.isnan(v["sw"]) or v["b"] - v["a"] < 5:
            continue
        refs.append(align(base, v))
    return base, refs


def choose(refs, top=TOP):
    if not refs:
        return []
    cost = np.array([r["cost"] for r in refs])
    shape = np.array([r["shape"] for r in refs])
    shape = np.where(
        np.isnan(shape), np.nanmedian(shape) if not np.isnan(shape).all() else 0, shape
    )
    rank = cost.argsort().argsort() + shape.argsort().argsort()
    return [refs[i] for i in np.argsort(rank)[:top]]


def vote(base, refs, s):
    """base 프레임마다, 이 손을 들고 있고 손이 잡힌 reference의 비율."""
    if not refs:
        return np.zeros(base["n"])
    return np.mean([(r["valid"][s] & r["raised"][s])[r["map"]] for r in refs], axis=0)


def plain_shape(R, s, frames, A, B, wt, cands, short):
    shapes = []
    for err, r in cands[
        : USE if (wt is not None and (short or not LONG_SINGLE)) else 1
    ]:
        S = r["R"][s][r["map"][frames]].copy()
        if wt is not None:
            ca = R[A] - r["R"][s][r["map"][A]]
            cb = R[B] - r["R"][s][r["map"][B]]
            S += (1 - wt)[:, None, None] * ca + wt[:, None, None] * cb
        elif A is not None or B is not None:
            e = A if A is not None else B
            fade = np.clip(1 - np.abs(frames - e) / FADE, 0, 1)
            S += fade[:, None, None] * (R[e] - r["R"][s][r["map"][e]])
        shapes.append(S)
    if shapes:
        return np.median(shapes, axis=0), "ref" if short else (
            "ref_long" if wt is not None else "ref_open"
        )
    if short:
        return (1 - wt)[:, None, None] * R[A] + wt[:, None, None] * R[B], "line"
    return None, ""


def palm_turn(R):
    """손바닥(손목, 검지 뿌리, 새끼 뿌리)으로 본 손의 방향. R: (k, 21, 3)."""
    u = R[:, 9] / np.linalg.norm(R[:, 9], axis=1, keepdims=True)
    v = R[:, 5] - R[:, 17]
    v = v - (v * u).sum(axis=1, keepdims=True) * u
    v = v / np.linalg.norm(v, axis=1, keepdims=True)
    return Rotation.from_matrix(
        np.stack([u, v, np.cross(u, v)], axis=2)
    )  # 열이 손바닥의 축


def split(R):
    """손의 점들 → (손의 방향, 손바닥 기준으로 본 손가락 모양)."""
    q = palm_turn(R)
    return q, np.stack([q[i].inv().apply(R[i]) for i in range(len(R))])


def between(qa, qb, wt):
    return Slerp([0.0, 1.0], Rotation.concatenate([qa, qb]))(np.clip(wt, 0, 1))


def turned_shape(R, s, frames, A, B, wt, cands, short):
    """plain_shape와 같지만 손의 방향은 회전으로, 손가락은 손바닥 기준 좌표에서 섞는다."""
    k = len(frames)
    ends = [e for e in (A, B) if e is not None]
    q_end, l_end = {}, {}
    for e in ends:
        q, loc = split(R[[e]])
        q_end[e], l_end[e] = q[0], loc[0]
    if not cands:
        if not short:
            return None, ""
        q = between(q_end[A], q_end[B], wt)
        loc = (1 - wt)[:, None, None] * l_end[A] + wt[:, None, None] * l_end[B]
        return np.stack([q[i].apply(loc[i]) for i in range(k)]), "line"
    locs, q_best = [], None
    for err, r in cands[:USE]:
        idx = r["map"][frames]
        q_r, l_r = split(r["R"][s][idx])
        q_e, l_e = {}, {}
        for e in ends:
            q, loc = split(r["R"][s][[r["map"][e]]])
            q_e[e], l_e[e] = q[0], loc[0]
        if wt is not None:
            l_r = (
                l_r
                + (1 - wt)[:, None, None] * (l_end[A] - l_e[A])
                + wt[:, None, None] * (l_end[B] - l_e[B])
            )
            fix = between(q_end[A] * q_e[A].inv(), q_end[B] * q_e[B].inv(), wt)
        elif ends:
            e = ends[0]
            fade = np.clip(1 - np.abs(frames - e) / FADE, 0, 1)
            l_r = l_r + fade[:, None, None] * (l_end[e] - l_e[e])
            fix = Rotation.concatenate([q_end[e] * q_e[e].inv()] * k)
        else:
            fix = Rotation.identity(k)
        if q_best is None:
            q_best = fix * q_r
        locs.append(l_r)
    loc = np.median(locs, axis=0)
    kind = "ref" if short else ("ref_long" if wt is not None else "ref_open")
    return np.stack([q_best[i].apply(loc[i]) for i in range(k)]), kind


def fill_side(base, refs, s, valid=None, max_gap=MAX_GAP, use_refs=True):
    """한 손을 메운다. 돌려주는 값: (손 (n, 21, 3) 화면 비율 좌표, 프레임별 방법).

    방법: ''(그대로) / line·ref(짧은 끊김) / ref_long(긴 끊김) / ref_open(한쪽 끝만 있는 끊김).
    valid를 주면 그 프레임만 손이 잡힌 것으로 본다(가리고 되살리는 시험용).
    """
    n, a, b = base["n"], base["a"], base["b"]
    valid = base["valid"][s].copy() if valid is None else valid.copy()
    R = np.where(valid[:, None, None], base["R"][s], np.nan)
    O = np.where(valid[:, None], base["O"][s], np.nan)
    hand = np.where(valid[:, None, None], base["hands"][s], np.nan)
    wristpx = base["P"][:, WRIST[s]]
    hs, sw, w, size = base["hs"], base["sw"], base["w"], base["size"]
    method = np.array([""] * n, dtype=object)
    pres = vote(base, refs, s)
    t_ms = base["time_ms"]
    o_med = np.nanmedian(O[a : b + 1], axis=0) if valid[a : b + 1].any() else None

    for first, last, _ in fg.runs(~valid):
        f, l = max(first, a), min(last, b)
        if f > l:
            continue
        A = first - 1 if first - 1 >= 0 and valid[first - 1] else None
        B = last + 1 if last + 1 < n and valid[last + 1] else None
        length = last - first + 1
        short = A is not None and B is not None and length <= max_gap
        frames = np.arange(f, l + 1)
        if not short:
            with np.errstate(invalid="ignore"):
                want = base["raised"][s][frames] & (pres[frames] >= VOTE)
            frames = frames[want]
            if not len(frames) or not use_refs:
                continue
        if np.isnan(wristpx[frames]).any() and not short:
            continue
        # 양 끝 사이의 비율 (시간 기준)
        if A is not None and B is not None:
            span = t_ms[B] - t_ms[A]
            wt = (t_ms[frames] - t_ms[A]) / span if span > 0 else (frames - A) / (B - A)
        else:
            wt = None
        need = list(frames) + [x for x in (A, B) if x is not None]
        cands = []
        if use_refs and (REF_SHORT or not short):
            for r in refs:
                mm = r["map"][need]
                if r["valid"][s][mm].all():
                    err = sum(
                        np.linalg.norm(R[e] - r["R"][s][r["map"][e]], axis=1).mean()
                        for e in (A, B)
                        if e is not None
                    )
                    cands.append((err, r))
            cands.sort(key=lambda c: c[0])
        if ROT:
            shape, kind = turned_shape(R, s, frames, A, B, wt, cands, short)
        else:
            shape, kind = plain_shape(R, s, frames, A, B, wt, cands, short)
        if shape is None:
            continue
        if BONES:
            if wt is not None:
                lengths = (1 - wt)[:, None] * bone_lengths(R[A]) + wt[
                    :, None
                ] * bone_lengths(R[B])
            elif A is not None or B is not None:
                lengths = np.tile(
                    bone_lengths(R[A if A is not None else B]), (len(frames), 1)
                )
            elif valid.any():
                lengths = np.tile(
                    np.nanmedian(bone_lengths(R[valid]), axis=0), (len(frames), 1)
                )
            else:
                lengths = bone_lengths(shape)
            shape = keep_bones(shape, lengths)
        # 손의 손목 위치
        if wt is not None:
            off = (1 - wt)[:, None] * O[A] + wt[:, None] * O[B]
        elif A is not None or B is not None:
            e = A if A is not None else B
            rest = o_med if o_med is not None else np.zeros(2)
            fade = np.clip(1 - np.abs(frames - e) / FADE, 0, 1)[:, None]
            off = fade * O[e] + (1 - fade) * rest
        elif o_med is not None:
            off = np.tile(o_med, (len(frames), 1))
        else:
            r = cands[0][1]
            off = r["O"][s][r["map"][frames]]
        # (해 보고 뺌: 흐릿한 몸 손목을 안 따라가게 하면 5~9프레임 끊김 오차가 0.23 → 0.28로 나빠진다)
        if short and (length < fg.ANCHOR_FROM or np.isnan(wristpx[frames]).any()):
            wa, wb = hand[A, 0, :2] * size, hand[B, 0, :2] * size
            wpos = (1 - wt)[:, None] * wa + wt[:, None] * wb
        else:
            wpos = wristpx[frames] + off * sw
        px = np.empty((len(frames), 21, 3))
        px[:, :, :2] = wpos[:, None, :] + shape[:, :, :2] * hs
        px[:, :, 2] = shape[:, :, 2] * hs
        hand[frames] = px / np.array([size[0], size[1], w])
        method[frames] = kind
    return hand, method


def unused_side(base, refs, s):
    a, b = base["a"], base["b"]
    share = base["valid"][s][a : b + 1].mean()
    return share < UNUSED_VALID and vote(base, refs, s)[a : b + 1].mean() < UNUSED_VOTE


def rest_arm(base, s):
    """이 손의 팔을 어깨에서 곧게 내린 몸 좌표 (화면 비율 좌표)."""
    P = base["P"].copy()
    sh = P[:, SHOULDER[s]]
    out = 0.12 if s == "left" else -0.12
    elbow = sh + np.array([out, 0.95]) * base["sw"]
    wrist = sh + np.array([out * 1.3, 1.8]) * base["sw"]
    P[:, ELBOW[s]] = elbow
    for j in ARM_POINTS[s][1:]:
        P[:, j] = wrist
    return P / base["size"]


def process(gloss):
    """단어 하나를 처리한다. 돌려주는 값: (base, 고른 reference들, 결과).

    결과: pose_xy(고친 몸 좌표), unused, 손별 좌표와 `<손>_method`, wrist_moved(팔 끝을 옮긴 거리).
    """
    base, refs = load_word(gloss)
    chosen = choose(refs)
    res = {"pose_xy": base["pose"][:, :, :2].copy(), "unused": {}}
    for s in SIDES:
        res["unused"][s] = bool(unused_side(base, chosen, s))
        hand, method = fill_side(base, chosen, s)
        if res["unused"][s]:
            hand[:] = np.nan
            method[:] = ""
            fixed = rest_arm(base, s)
            for j in ARM_POINTS[s]:
                res["pose_xy"][:, j] = fixed[:, j]
        res[s], res[f"{s}_method"] = hand, method
    res["wrist_moved"] = {s: np.zeros(base["n"]) for s in SIDES}
    if HANDBASE:
        # 팔은 손이 있는 곳에서 끝난다: 몸 손목(과 몸 모델의 손 점 3개)을 손의 손목 자리로 옮긴다
        for s in SIDES:
            if res["unused"][s]:
                continue
            off = res[s][:, 0, :2] - res["pose_xy"][:, WRIST[s]]
            have = np.flatnonzero(~np.isnan(off[:, 0]))
            if not len(have):
                continue
            idx = np.arange(base["n"])
            d = np.stack([np.interp(idx, have, off[have, c]) for c in range(2)], axis=1)
            away = np.abs(idx[:, None] - have[None, :]).min(axis=1)
            d *= np.clip(1 - np.maximum(away - 1, 0) / FADE, 0, 1)[
                :, None
            ]  # 검출에서 멀어지면 줄어든다
            gap_ok = np.ones(base["n"], bool)
            for f, l, _ in fg.runs(np.isnan(off[:, 0])):
                if l - f + 1 > MAX_GAP:
                    mid = np.arange(f, l + 1)
                    gap_ok[mid] = np.minimum(mid - f + 1, l - mid + 1) <= FADE
            d[~gap_ok] = 0
            for j in POSE_HAND[s]:
                res["pose_xy"][:, j] += d
            res["wrist_moved"][s] = np.hypot(*(d * base["size"]).T) / base["palm2"]
    return base, chosen, res


def ranges(frames) -> str:
    """프레임 번호들을 "3, 7~9"처럼 줄여 적는다."""
    frames = sorted(int(f) for f in frames)
    out, i = [], 0
    while i < len(frames):
        j = i
        while j + 1 < len(frames) and frames[j + 1] == frames[j] + 1:
            j += 1
        out.append(str(frames[i]) if i == j else f"{frames[i]}~{frames[j]}")
        i = j + 1
    return ", ".join(out)


def summarize(base, chosen, res) -> dict:
    """단어 하나의 결과를 구간 안에서 요약한다. 손마다 앞 글자(l_, r_)를 붙인 열로 적는다."""
    a, b = base["a"], base["b"]
    seg = np.arange(a, b + 1)
    row = {"gloss": base["row"].gloss, "start": a, "end": b, "refs": len(chosen)}
    for s in SIDES:
        m = res[f"{s}_method"][seg]
        p = s[0]
        for kind in ("wrong", "dup", "odd", "back"):
            row[f"{p}_{kind}"] = ranges(seg[base[kind][s][seg]])
        row[f"{p}_crop"] = "" if res["unused"][s] else ranges(seg[base["crop"][s][seg]])
        row[f"{p}_short"] = ranges(seg[(m == "line") | (m == "ref")])
        row[f"{p}_long"] = ranges(seg[m == "ref_long"])
        row[f"{p}_open"] = ranges(seg[m == "ref_open"])
        row[f"{p}_unused"] = res["unused"][s]
        # 구간 앞뒤에서 손이 아직 올라오는 중인 프레임은 정상이라, 안쪽에 남은 빈 프레임만 센다
        missing = np.isnan(res[s][seg, 0, 0]) & base["raised"][s][seg]
        has = np.flatnonzero(~np.isnan(res[s][seg, 0, 0]))
        if len(has):
            missing[: has[0]] = False
            missing[has[-1] + 1 :] = False
        row[f"{p}_left_missing"] = "" if res["unused"][s] else ranges(seg[missing])
        row[f"{p}_wrist_moved"] = int((res["wrist_moved"][s][seg] > 0.5).sum())
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keypoints", type=Path, nargs="+", required=True)
    parser.add_argument("--crop", type=Path, nargs="*", default=[])
    parser.add_argument("--motion-segments", type=Path, required=True)
    parser.add_argument("--ref-segments", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="단어별 요약 CSV")
    parser.add_argument("--save", type=Path, help="단어별 결과를 npz로 저장할 폴더")
    parser.add_argument(
        "--gloss", nargs="*", help="이 단어만 (주지 않으면 모션 DB 전체)"
    )
    args = parser.parse_args(argv)

    configure(args.keypoints, args.motion_segments, args.ref_segments, args.crop)
    seg = segments()
    words = args.gloss or sorted(seg[seg.role == "motion_db"].gloss.unique())
    rows = []
    for gloss in words:
        base, chosen, res = process(gloss)
        rows.append(summarize(base, chosen, res))
        if args.save:
            args.save.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                args.save / f"{gloss}.npz",
                start=base["a"],
                end=base["b"],
                pose_xy=res["pose_xy"],
                **{s: res[s] for s in SIDES},
                **{f"{s}_method": res[f"{s}_method"].astype(str) for s in SIDES},
            )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"단어 {len(rows)}개 -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
