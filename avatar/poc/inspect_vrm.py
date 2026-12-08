"""아바타 후보(.vrm)가 수어에 필요한 뼈·표정·이용 조건을 갖췄는지 검사한다.

Blender 없이 파이썬만으로 돈다 (표준 라이브러리만 사용).
    python3 inspect_vrm.py model.vrm [결과.json]

검사 항목
1. VRM 휴머노이드 손가락 뼈 30개 (양손 x 5손가락 x 3마디)
2. 수어에 쓰는 몸 뼈 (척추·목·머리·어깨·팔·손)
3. ARKit(퍼펙트 싱크) 표정 52개: 메시 모프 타깃 이름 또는 VRM 커스텀 표정 이름에서 찾음
4. VRM 메타의 이용 조건 (수정·재배포·상업 이용·크레딧)
VRM 0.x와 1.0 모두 지원한다.
"""

import json
import re
import struct
import sys

ARKIT_52 = [
    "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight",
    "jawForward", "jawLeft", "jawOpen", "jawRight",
    "mouthClose", "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight",
    "mouthFunnel", "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthPressLeft", "mouthPressRight", "mouthPucker", "mouthRight",
    "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
    "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight",
    "noseSneerLeft", "noseSneerRight", "tongueOut",
]

FINGER_BONES = []
for _side in ("left", "right"):
    for _f in ("Thumb", "Index", "Middle", "Ring", "Little"):
        _parts = ("Metacarpal", "Proximal", "Distal") if _f == "Thumb" else ("Proximal", "Intermediate", "Distal")
        FINGER_BONES += [f"{_side}{_f}{p}" for p in _parts]

BODY_BONES = [
    "hips", "spine", "chest", "neck", "head",
    "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
    "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
]
NICE_TO_HAVE = ["upperChest", "leftEye", "rightEye", "jaw"]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def read_gltf_json(path: str) -> dict:
    with open(path, "rb") as f:
        head = f.read(20)
        if head[:4] != b"glTF":
            raise SystemExit(f"{path}: glTF 바이너리(.vrm/.glb)가 아닙니다")
        length = struct.unpack("<I", head[12:16])[0]
        return json.loads(f.read(length))


def humanoid(j: dict) -> tuple[str, dict]:
    ext = j.get("extensions", {})
    nodes = j.get("nodes", [])
    if "VRMC_vrm" in ext:  # VRM 1.0
        hb = ext["VRMC_vrm"]["humanoid"]["humanBones"]
        return "1.0", {k: nodes[v["node"]].get("name", str(v["node"])) for k, v in hb.items()}
    if "VRM" in ext:  # VRM 0.x: 엄지 이름이 Proximal/Intermediate/Distal
        out = {}
        for b in ext["VRM"]["humanoid"]["humanBones"]:
            name = b["bone"]
            m = re.match(r"(left|right)Thumb(Proximal|Intermediate)$", name)
            if m:
                name = f"{m.group(1)}Thumb{'Metacarpal' if m.group(2) == 'Proximal' else 'Proximal'}"
            out[name] = nodes[b["node"]].get("name", str(b["node"]))
        return "0.x", out
    return "none", {}


def morph_names(j: dict) -> list[str]:
    names = []
    for m in j.get("meshes", []):
        tn = m.get("extras", {}).get("targetNames")
        if not tn:
            prims = m.get("primitives", [])
            tn = prims[0].get("extras", {}).get("targetNames", []) if prims else []
        names += tn
    ext = j.get("extensions", {})
    if "VRMC_vrm" in ext:
        names += list(ext["VRMC_vrm"].get("expressions", {}).get("custom", {}).keys())
    if "VRM" in ext:
        names += [g.get("name", "") for g in ext["VRM"].get("blendShapeMaster", {}).get("blendShapeGroups", [])]
    return names


def arkit_hits(names: list[str]) -> list[str]:
    normed = [norm(n) for n in names]
    hits = []
    for a in ARKIT_52:
        na = norm(a)
        if any(n == na or n.endswith(na) for n in normed):
            hits.append(a)
    return hits


def license_info(j: dict, version: str) -> dict:
    ext = j.get("extensions", {})
    if version == "1.0":
        meta = dict(ext["VRMC_vrm"].get("meta", {}))
        meta.pop("thumbnailImage", None)
        keys = ["name", "authors", "licenseUrl", "avatarPermission", "commercialUsage",
                "creditNotation", "allowRedistribution", "modification", "otherLicenseUrl"]
        return {k: meta.get(k) for k in keys if k in meta}
    if version == "0.x":
        meta = ext["VRM"].get("meta", {})
        keys = ["title", "author", "licenseName", "otherPermissionUrl", "otherLicenseUrl",
                "allowedUserName", "commercialUssageName", "violentUssageName"]
        return {k: meta.get(k) for k in keys if k in meta}
    return {}


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    path = sys.argv[1]
    j = read_gltf_json(path)
    version, hmap = humanoid(j)
    names = morph_names(j)
    hits = arkit_hits(names)
    report = {
        "file": path,
        "vrm_version": version,
        "fingers": {"found": sum(b in hmap for b in FINGER_BONES), "need": len(FINGER_BONES),
                    "missing": [b for b in FINGER_BONES if b not in hmap]},
        "body_missing": [b for b in BODY_BONES if b not in hmap],
        "nice_to_have_missing": [b for b in NICE_TO_HAVE if b not in hmap],
        "arkit52": {"found": len(hits), "need": 52, "missing": [a for a in ARKIT_52 if a not in hits]},
        "morph_target_count": len(names),
        "morph_targets_sample": names[:60],
        "license": license_info(j, version),
    }
    report["verdict"] = {
        "fingers_ok": report["fingers"]["found"] == len(FINGER_BONES),
        "body_ok": not report["body_missing"],
        "arkit52_ok": len(hits) == 52,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    main()
