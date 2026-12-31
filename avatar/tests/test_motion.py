"""키포인트 읽기, 팔·손 동작, 표정."""

import json

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from avatar.renderer.doll import Doll
from avatar.renderer.expression import BLENDSHAPES, SHAPES
from avatar.renderer.fingerspelling import double_letter_slides, letter_shape
from avatar.renderer.geometry import angle_between, unit
from avatar.renderer.keypoints import InvalidMotion, read_motion
from avatar.renderer.pipeline import perform
from avatar.renderer.retarget import HAND_RADIUS, LEAD_FRAMES, Retargeter
from avatar.renderer.service import SCHEMA_ROOT
from avatar.tests.fake_person import frame, hand, sentence, to_shoulder

FRONT = np.array([0.20, 0.35, -0.05])  # 오른손을 어깨 앞에 든 자리
MIRROR = np.array([-1, 1, 1])


@pytest.fixture(scope="module")
def doll():
    return Doll()


@pytest.fixture(scope="module")
def retarget(doll):
    return Retargeter(doll)


def run(doll, retarget, *words, **options):
    return perform(doll, retarget, read_motion(*sentence(words, **options)))


def bone(doll, performance, name, at):
    index = doll.bones[name]
    return performance.rotation[at, index], performance.origin[at, index]


def pointing(doll, performance, name, at):
    rotation, _ = bone(doll, performance, name, at)
    return rotation @ unit(doll.tail(name) - doll.head(name))


# ---- 인형 파일 ----------------------------------------------------------


def test_every_face_is_a_quad(doll):
    corners = np.sort(doll.quads, axis=1)
    assert doll.quads.shape[1] == 4
    assert (np.diff(corners, axis=1) > 0).all()


def test_rest_pose_does_not_move_the_surface(doll):
    rotation = np.tile(np.eye(3), (len(doll.bones), 1, 1))
    vertices, _ = doll.skin(rotation, doll.bone_head, doll.vertices, doll.normals)
    assert np.abs(vertices - doll.vertices).max() < 1e-4


@pytest.mark.parametrize("amount", [0.2, 0.33, 0.5, 0.9, 1.0])
def test_eyelid_stays_outside_the_eyeball(doll, amount):
    vertices, _ = doll.face({"blinkL": amount, "blinkR": amount}, np.zeros(2))
    lids = np.unique(np.concatenate([doll.shapes[f"blink{s}@100"][0] for s in "LR"]))
    for ball, center in doll.eyes:
        radius = np.linalg.norm(doll.vertices[ball] - center, axis=1).max()
        near = lids[np.linalg.norm(doll.vertices[lids] - center, axis=1) < 0.03]
        # 눈꺼풀 안쪽 테두리는 원래 눈알에 거의 붙어 있어 여유를 조금 둔다
        before = np.linalg.norm(doll.vertices[near] - center, axis=1)
        after = np.linalg.norm(vertices[near] - center, axis=1)
        assert (after > np.minimum(before, radius) - 0.0008).all()


# ---- 손과 팔 ------------------------------------------------------------


def test_index_finger_up_with_palm_to_the_viewer(doll, retarget):
    shape = hand(up=(0, 0, 1), palm=(0, 1, 0), folded=(2, 3, 4))
    done = run(doll, retarget, ("UP", [frame(right=(FRONT, shape))] * 20))
    middle = LEAD_FRAMES + 10
    assert pointing(doll, done, "index3R", middle)[2] > 0.97
    rotation, _ = bone(doll, done, "handR", middle)
    assert (rotation @ [0, 0, -1])[1] > 0.95  # 손바닥이 앞을 본다
    for name in ("middle2R", "ring2R", "little2R"):
        assert pointing(doll, done, name, middle)[2] < 0


def test_left_hand_mirrors_the_right(doll, retarget):
    shape = hand(up=(-0.5, 0.2, 1), palm=(-1, 0.3, 0), folded=(3, 4))
    right = run(doll, retarget, ("UP", [frame(right=(FRONT, shape))] * 20))
    left = run(
        doll, retarget, ("UP", [frame(left=(FRONT * MIRROR, shape * MIRROR))] * 20)
    )
    for name in ("hand", "index3", "thumb2", "little1", "foreA"):
        _, a = bone(doll, right, name + "R", 24)
        _, b = bone(doll, left, name + "L", 24)
        assert np.allclose(a, b * MIRROR, atol=2e-3), name


def test_unused_hand_hangs_down(doll, retarget):
    done = run(doll, retarget, ("UP", [frame(right=(FRONT, hand()))] * 20))
    _, wrist = bone(doll, done, "handL", 24)
    assert wrist[2] < 1.0


def test_words_are_joined_without_jumps(doll, retarget):
    high = frame(right=(np.array([0.25, 0.3, 0.2]), hand()))
    low = frame(
        right=(np.array([0.05, 0.3, -0.25]), hand(up=(-1, 0, 0), palm=(0, 0, -1)))
    )
    done = run(doll, retarget, ("UP", [high] * 15), ("SMALL", [low] * 15))
    index = doll.bones["handR"]
    speed = np.linalg.norm(np.diff(done.origin[:, index], axis=0), axis=1)
    spin = angle_between(done.rotation[1:, index], done.rotation[:-1, index])
    assert speed.max() < 0.12
    assert spin.max() < 40
    assert np.isfinite(done.rotation).all() and np.isfinite(done.origin).all()


def test_lost_frames_are_filled(doll, retarget):
    lost = frame(right=(FRONT, hand())) | {"right_hand": None, "right_hand_world": None}
    clip = [frame(right=(FRONT, hand()))] * 8 + [lost] * 4
    clip += [frame(right=(FRONT, hand()))] * 8
    done = run(doll, retarget, ("UP", clip))
    _, wrist = bone(doll, done, "handR", slice(LEAD_FRAMES + 3, LEAD_FRAMES + 17))
    assert np.ptp(wrist, axis=0).max() < 0.02


def test_same_hand_found_twice_is_used_once(doll, retarget):
    double = frame(right=(FRONT, hand()))
    double["left_hand"] = double["right_hand"]
    double["left_hand_world"] = double["right_hand_world"]
    done = run(doll, retarget, ("UP", [double] * 20))
    assert bone(doll, done, "handL", 24)[1][2] < 1.0
    assert bone(doll, done, "handR", 24)[1][2] > 1.2


def test_swapped_hand_name_is_corrected(doll, retarget):
    wrong = frame(right=(FRONT, hand()))
    for name in ("hand", "hand_world"):
        wrong[f"left_{name}"], wrong[f"right_{name}"] = wrong[f"right_{name}"], None
    done = run(doll, retarget, ("UP", [wrong] * 20))
    assert bone(doll, done, "handL", 24)[1][2] < 1.0
    assert bone(doll, done, "handR", 24)[1][2] > 1.2


@pytest.mark.parametrize(("gloss", "touches"), [("MY", True), ("YOU", False)])
def test_contact_words_reach_the_body(doll, retarget, gloss, touches):
    flat = hand(up=(-1, 0, 0.2), palm=(0, -1, 0))
    chest = frame(right=(np.array([0.08, 0.30, -0.12]), flat))
    done = run(doll, retarget, (gloss, [chest] * 20))
    fingers = [
        i for n, i in doll.bones.items() if n[:-2] in ("index", "middle", "ring")
    ]
    gap = doll.body_distance(done.origin[24, fingers]).min()
    assert gap > HAND_RADIUS - 0.006  # 뚫지 않는다
    assert (gap < 0.03) == touches


def test_hand_inside_the_body_is_pushed_out(doll, retarget):
    inside = frame(
        right=(np.array([0.05, -0.05, -0.15]), hand(up=(-1, 0, 0), palm=(0, -1, 0)))
    )
    done = run(doll, retarget, ("YOU", [inside] * 20))
    hands = [i for n, i in doll.bones.items() if n.endswith("3R") or n == "handR"]
    assert doll.body_distance(done.origin[20:30, hands]).min() > 0.004


# ---- 표정 ---------------------------------------------------------------


def shape(done, name):
    return done.face.shapes[:, SHAPES.index(name)]


def test_source_smile_reaches_the_doll(doll, retarget):
    values = [0.0] * 52
    for side in ("Left", "Right"):
        values[BLENDSHAPES.index(f"mouthSmile{side}")] = 0.8
    clip = [frame(right=(FRONT, hand()), blendshapes=values)] * 20
    assert len(BLENDSHAPES) == 52
    assert shape(run(doll, retarget, ("HAPPY", clip)), "smile")[24] > 0.6


@pytest.mark.parametrize(
    ("kind", "raised", "lowered"),
    [
        ("yn_question", "browOuterUp", "browDown"),
        ("wh_question", "browDown", "browOuterUp"),
    ],
)
def test_question_brows(doll, retarget, kind, raised, lowered):
    clip = [frame(right=(FRONT, hand()))] * 30
    done = run(doll, retarget, ("YOU", clip), sentence_type=kind)
    assert shape(done, raised)[LEAD_FRAMES + 20] > 0.6
    assert shape(done, lowered)[LEAD_FRAMES + 20] < 0.2


def test_only_negation_shakes_the_head(doll, retarget):
    clip = [frame(right=(FRONT, hand()))] * 40
    no = run(doll, retarget, ("NOT", clip), sentence_type="negation")
    yes = run(doll, retarget, ("NOT", clip))
    assert np.ptp(no.face.head[:, 2]) > 8
    assert np.ptp(yes.face.head[:, 2]) == 0


# ---- 좌표 이름 ------------------------------------------------------------


def moving_words():
    """몸이 조금 움직이고 어깨가 기운 채 한 손, 두 손을 쓰며, 손을 잠깐 놓치는 두 단어."""

    def clip(two_hands):
        frames = []
        for i in range(24):
            t = i / 23
            at = np.array([0.16 - 0.10 * t, 0.25, 0.05 + 0.18 * t])
            right = (at, hand(up=(0.3 * t, 0.2, 1), folded=(3, 4)))
            left = (at * MIRROR, hand(side="L")) if two_hands else None
            f = frame(right, left)
            solid = np.reshape(f["pose_world"], (33, 3))
            flat = np.reshape(f["pose"], (33, 4))
            solid[11, 1] += 0.03  # 한쪽 어깨가 처짐
            flat[11, 1] += 0.03 / 1.2
            solid += [0.01 * t, 0, 0.05 * np.sin(5 * t)]  # 골반 짐작의 흔들림
            f["pose_world"] = solid.ravel().tolist()
            f["pose"] = flat.ravel().tolist()
            if i in (10, 11):
                f["right_hand"] = f["right_hand_world"] = None
            frames.append(f)
        return frames

    return [("STAR", clip(False)), ("WORLD", clip(True))]


def test_shoulder_coords_give_the_same_motion(doll, retarget):
    message, raw = sentence(moving_words())
    new = to_shoulder(message, raw)
    schema = json.loads(
        (SCHEMA_ROOT / "motion-keypoints.schema.json").read_text("utf-8")
    )
    for document in (raw, new):
        Draft202012Validator(schema).validate(document)
    assert new["frames"][0]["pose"] != raw["frames"][0]["pose"]
    before = perform(doll, retarget, read_motion(message, raw))
    after = perform(doll, retarget, read_motion(message, new))
    assert np.ptp(before.origin, axis=0).max() > 0.1  # 실제로 움직이는 동작이다
    np.testing.assert_allclose(after.rotation, before.rotation, atol=1e-6)
    np.testing.assert_allclose(after.origin, before.origin, atol=1e-6)


# ---- 입력 검사 ------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"coords": "shoulder"}, "coords"),
        ({"coords": []}, "coords"),
        ({"coords": {}}, "coords"),
        ({"version": 1}, "version"),
        ({"coords": "shoulder-v1"}, "version"),
        ({"trace_id": "other"}, "trace_id"),
        ({"fps": 25}, "30프레임"),
        ({"frame_count": 3}, "frame_count"),
        ({"frames": [{"pose": [1, 2]}] * 5}, "값 개수"),
        ({"frames": [{"pose": [float("nan")] * 132}] * 5}, "숫자가 아닌"),
    ],
)
def test_bad_document_is_refused(change, reason):
    message, document = sentence([("UP", [frame()] * 5)])
    with pytest.raises(InvalidMotion, match=reason):
        read_motion(message, document | change)


def test_segment_outside_the_frames_is_refused():
    message, document = sentence([("UP", [frame()] * 5)])
    message["payload"]["segments"][0]["end_frame"] = 5
    with pytest.raises(InvalidMotion, match="구간"):
        read_motion(message, document)


def test_no_person_at_all_still_gives_a_resting_doll(doll, retarget):
    done = run(doll, retarget, ("UP", [None] * 5))
    assert bone(doll, done, "handR", 10)[1][2] < 1.0
    assert np.isfinite(done.rotation).all()


# ---- 지문자 -------------------------------------------------------------


@pytest.mark.parametrize("letter, over", [("T", 1), ("N", 2), ("M", 3)])
def test_thumb_comes_out_beside_the_fingers_covering_it(retarget, letter, over):
    fingers, thumb = letter_shape(letter)
    still = np.eye(3)[None]
    turned = retarget.finger_rotations(still, fingers[None], thumb[None])
    joints = retarget.hand_points(still, turned)[0, 1:].reshape(5, 4, 3)
    tip, middle = joints[0, 3], joints[1:, 1:3].mean(1)
    assert middle[over, 1] < tip[1] < middle[over - 1, 1]  # 덮은 손가락과 다음 사이
    for finger in middle[:over]:  # 엄지가 지나가는 자리는 덮은 손가락보다 안쪽(손등 쪽)
        assert np.interp(-finger[1], -joints[0, :, 1], joints[0, :, 2]) > finger[2]


def test_letter_ignores_the_fingers_in_the_keypoints(doll, retarget):
    clips = [[frame(right=(FRONT, hand(folded=f)))] * 20 for f in ((), (1, 2, 3, 4))]
    a, b = (run(doll, retarget, ("FS-M", clip)) for clip in clips)
    word = run(doll, retarget, ("UP", clips[0]))
    for name in ("thumb3", "index2", "little3"):
        shapes = [
            done.rotation[24, doll.bones["handR"]].T
            @ done.rotation[24, doll.bones[name + "R"]]
            for done in (a, b, word)
        ]
        assert np.allclose(shapes[0], shapes[1], atol=1e-6)
        assert angle_between(shapes[0], shapes[2]) > 20


def test_letters_in_a_row_change_shape_gradually(doll, retarget):
    clip = [frame(right=(FRONT, hand()))] * 15
    done = run(doll, retarget, *((f"FS-{c}", clip) for c in "MANT"))
    for name in ("index1", "middle2", "thumb1"):
        turned = done.rotation[:, doll.bones[name + "R"]]
        assert angle_between(turned[1:], turned[:-1]).max() < 25


def test_camera_comes_close_only_for_letters(doll, retarget):
    clip = [frame(right=(FRONT, hand()))] * 40
    done = run(doll, retarget, ("UP", clip), ("FS-M", clip), ("FS-N", clip))
    word, letters = LEAD_FRAMES + 10, slice(LEAD_FRAMES + 50, LEAD_FRAMES + 125)
    assert done.closeness[word] < 0.01
    assert done.closeness[letters].min() > 0.9  # 글자 사이에서 물러나지 않는다
    assert np.abs(np.diff(done.closeness)).max() < 0.12


def test_wrist_stays_put_while_spelling(doll, retarget):
    shapes = [hand(folded=f) for f in ((), (1, 2, 3, 4), (3, 4), (2,))]
    words = [
        (f"FS-{c}", [frame(right=(FRONT, shape))] * 15)
        for c, shape in zip("MARY", shapes, strict=True)
    ]
    done = run(doll, retarget, *words)
    _, wrist = bone(doll, done, "handR", slice(LEAD_FRAMES + 5, -LEAD_FRAMES - 5))
    assert np.ptp(wrist, axis=0).max() < 0.005


def test_only_the_raised_hand_spells(doll, retarget):
    low = np.array([-0.2, 0.25, -0.4])
    both = frame(right=(FRONT, hand()), left=(low, hand(side="L")))
    done = run(doll, retarget, ("FS-M", [both] * 20))
    assert bone(doll, done, "handR", 24)[1][2] > 1.2
    assert bone(doll, done, "handL", 24)[1][2] < 1.0


def test_double_letters_slide_outward(doll, retarget):
    glosses = ["FS-P", "FS-P", "FS-E", "FS-T", "FS-T", "EAT", "FS-T"]
    assert double_letter_slides(glosses) == [0, 1, 1, 1, 2, 0, 0]
    # 워커가 보내는 모양: 글자 하나에 15프레임, 글자 사이 빈 구간 없음
    clip = [frame(right=(FRONT, hand()))] * 15
    done = run(doll, retarget, *((f"FS-{c}", clip) for c in "OCCH"), gap=0)
    _, wrist = bone(doll, done, "handR", slice(None))
    first, second, after = wrist[LEAD_FRAMES + np.array([22, 37, 52])]
    assert 0.03 < second[0] - first[0] < 0.04
    assert np.allclose(second, after, atol=0.003)
    for name in ("index1", "middle2", "thumb1"):
        turned = done.rotation[LEAD_FRAMES:-LEAD_FRAMES, doll.bones[name + "R"]]
        assert angle_between(turned[1:], turned[:-1]).max() < 25
