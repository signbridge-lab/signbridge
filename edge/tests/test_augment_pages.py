import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import augment_pages as ap


@pytest.mark.parametrize("seed", range(40))
def test_boxes_follow_warped_pixels(seed):
    """박스 자리를 하얗게 칠해 변형한 뒤, 하얀 부분과 계산한 박스를 비교한다."""
    height, width = 900, 700
    boxes = np.array([[0.1, 0.08, 0.8, 0.3], [0.3, 0.6, 0.95, 0.9]])
    warp = ap.PageWarp((width, height), random.Random(seed))
    out_w, out_h = warp.out_size
    black = np.zeros((out_h, out_w, 3), np.uint8)

    for box, moved in zip(boxes, warp.boxes(boxes), strict=True):
        page = np.zeros((height, width, 3), np.uint8)
        x1, y1, x2, y2 = (box * [width, height, width, height]).round().astype(int)
        page[y1:y2, x1:x2] = 255
        ys, xs = np.nonzero(warp.image(page, black)[..., 0] > 60)
        found = [xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]
        assert np.abs(moved * [out_w, out_h, out_w, out_h] - found).max() <= 2.5


@pytest.mark.parametrize("seed", range(40))
def test_whole_page_stays_in_frame(seed):
    warp = ap.PageWarp((700, 900), random.Random(seed))
    points = warp._forward(warp._outline(0, 0, 700, 900))
    assert points.min() >= -1e-6
    assert (points <= np.array(warp.out_size) + 1e-6).all()


@pytest.mark.parametrize("seed", range(20))
def test_curl_inverse_undoes_forward(seed):
    curl = ap.PageCurl(700, 900, random.Random(seed))
    points = np.random.default_rng(seed).uniform([0, 0], [700, 900], (200, 2))
    seen = curl.forward(points)
    assert np.allclose(np.stack(curl.inverse(seen[:, 0], seen[:, 1]), axis=1), points, atol=0.05)


def test_same_seed_gives_same_result():
    page = np.random.default_rng(1).integers(0, 255, (300, 200, 3), np.uint8)
    boxes = np.array([[0.2, 0.2, 0.7, 0.5]])
    first, second, other = (ap.augment(page, boxes, seed) for seed in (5, 5, 6))
    assert np.array_equal(first[0], second[0]) and np.array_equal(first[1], second[1])
    assert first[0].shape != other[0].shape or not np.array_equal(first[0], other[0])


def test_tilt_ratio_matches_plan():
    rng = random.Random(0)
    tilts = np.abs([ap.pick_tilt(rng) for _ in range(20000)])
    assert tilts.max() <= 15
    assert np.mean(tilts < 3) == pytest.approx(0.50, abs=0.02)
    assert np.mean(tilts >= 8) == pytest.approx(0.15, abs=0.02)


def test_split_spread_moves_boxes_to_each_side():
    page = np.zeros((100, 200, 3), np.uint8)
    left, right = ap.split_spread(page, np.array([[0.6, 0.1, 0.9, 0.5]]))
    assert left[0] == "_L" and len(left[2]) == 0 and left[1].shape == (100, 100, 3)
    assert right[0] == "_R" and np.allclose(right[2], [[0.2, 0.1, 0.8, 0.5]])


def test_split_spread_keeps_text_over_the_middle():
    page = np.zeros((100, 200, 3), np.uint8)
    parts = ap.split_spread(page, np.array([[0.4, 0.1, 0.6, 0.5]]))
    assert len(parts) == 1 and parts[0][1].shape == page.shape


def test_labels_round_trip(tmp_path):
    boxes = np.array([[0.1, 0.2, 0.5, 0.6], [0.3, 0.7, 0.9, 0.95]])
    ap.write_boxes(tmp_path / "a.txt", boxes)
    assert np.allclose(ap.read_boxes(tmp_path / "a.txt"), boxes, atol=1e-5)
    ap.write_boxes(tmp_path / "empty.txt", np.zeros((0, 4)))
    assert ap.read_boxes(tmp_path / "empty.txt").shape == (0, 4)
