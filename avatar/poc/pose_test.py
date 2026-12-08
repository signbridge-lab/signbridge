"""VRM 아바타로 ASL 손 모양 4개(5·A·V·F)와 문법 표정 3개를 만들어 렌더링하는 첫 시험.

    blender -b -P pose_test.py -- model.glb out_dir
    (또는 pip의 bpy 모듈: python pose_test.py model.glb out_dir)

VRM Add-on 없이 glTF 가져오기만 쓴다(.vrm 파일을 .glb로 복사해서 넣는다).
뼈 축 방향에 의존하지 않도록 포즈를 월드 기준 회전으로 만든다.
현재는 VRoid 계열 뼈 이름(J_Bip_L_*)과 표정 이름(Fcl_*)을 가정한다."""
import math, os, sys
import bpy
from mathutils import Matrix, Vector, Quaternion

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
MODEL, OUT = argv[0], argv[1]
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=MODEL)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
P = arm.pose.bones
S = "L"
FING = ["Thumb", "Index", "Middle", "Ring", "Little"]
def bn(f, i): return f"J_Bip_{S}_{f}{i}"

def upd(): bpy.context.view_layer.update()

def rot_about(pb, axis, ang, pivot=None):
    axis = Vector(axis).normalized()
    h = Vector(pivot) if pivot is not None else pb.head.copy()
    R = Quaternion(axis, ang).to_matrix().to_4x4()
    pb.matrix = Matrix.Translation(h) @ R @ Matrix.Translation(-h) @ pb.matrix
    upd()

def head(name): return P[name].head.copy()

def tip(f):
    # glTF의 손끝 노드(*_end)가 있으면 실제 손끝 위치를 쓴다
    e = bpy.data.objects.get(bn(f, 3) + "_end")
    if e is not None:
        return arm.matrix_world.inverted() @ e.matrix_world.translation
    a, b = head(bn(f, 2)), head(bn(f, 3))
    return b + (b - a) * 0.8

def palm_normal():
    w = head(f"J_Bip_{S}_Hand"); i = head(bn("Index", 1)); l = head(bn("Little", 1))
    n = (i - w).cross(l - w).normalized()
    return -n if S == "L" else n

def finger_dir(f, k):
    a = head(bn(f, k)); b = head(bn(f, k + 1)) if k < 3 else tip(f)
    return (b - a).normalized()

def curl(f, angles):
    # 경첩 관절: 굽힘 축은 손가락마다 한 번만 계산하고 세 마디 모두 같은 축으로 굽힌다.
    # (마디마다 축을 새로 구하면 이미 굽은 손가락에서 축이 뒤틀려 손가락이 옆으로 꺾인다)
    axis = finger_dir(f, 1).cross(palm_normal()).normalized()
    for k, ang in enumerate(angles, start=1):
        if ang: rot_about(P[bn(f, k)], axis, math.radians(ang))

def spread(f, ang):
    n = palm_normal(); d = finger_dir(f, 1)
    side = (head(bn(f, 1)) - head(bn("Middle", 1)))
    side = (side - n * side.dot(n)).normalized()
    rot_about(P[bn(f, 1)], d.cross(side), math.radians(ang))

def reach(chain, end_fn, target, iters=30):
    """CCD IK: chain 뼈들을 돌려 end_fn()이 target에 닿게."""
    for _ in range(iters):
        for name in reversed(chain):
            h = head(name); e = end_fn()
            a, b = (e - h), (target - h)
            if a.length < 1e-6 or b.length < 1e-6: continue
            ang = a.angle(b)
            if ang < 1e-4: continue
            rot_about(P[name], a.cross(b), min(ang, math.radians(10)))
        if (end_fn() - target).length < 0.003: break

def reset():
    for pb in P:
        pb.matrix_basis = Matrix.Identity(4)
    upd()

def raise_arm():
    # 아래팔을 세우고(손이 위로), 손바닥이 앞(-Y)을 보게
    rot_about(P[f"J_Bip_{S}_LowerArm"], (0, 1, 0), math.radians(-90))
    rot_about(P[f"J_Bip_{S}_LowerArm"], (0, 0, 1), math.radians(-90))
    # 위팔을 몸쪽으로 약간 내림
    rot_about(P[f"J_Bip_{S}_UpperArm"], (0, 1, 0), math.radians(35))

HANDSHAPES = {}
def hs(name):
    def deco(fn): HANDSHAPES[name] = fn; return fn
    return deco

@hs("ASL_5_spread")
def _5():
    spread("Index", 10); spread("Ring", 8); spread("Little", 18)
    rot_about(P[bn("Thumb", 1)], palm_normal().cross(finger_dir("Thumb", 1)), math.radians(-15))

@hs("ASL_A_fist")
def _a():
    for f in ["Index", "Middle", "Ring", "Little"]:
        curl(f, [85, 95, 60])
    # 엄지는 검지 옆에 붙임
    target = head(bn("Index", 2)) + palm_normal() * 0.0 + (head(bn("Index", 2)) - head(bn("Index", 1))) * 0.2
    reach([bn("Thumb", 1), bn("Thumb", 2)], lambda: tip("Thumb"), target)

@hs("ASL_V")
def _v():
    spread("Index", 12); spread("Middle", 8)
    curl("Ring", [85, 95, 60]); curl("Little", [85, 95, 60])
    target = head(bn("Ring", 2)) + palm_normal() * 0.012
    reach([bn("Thumb", 1), bn("Thumb", 2), bn("Thumb", 3)], lambda: tip("Thumb"), target)

@hs("ASL_F_ok")
def _f():
    curl("Index", [50, 75, 50])
    spread("Middle", -3); spread("Ring", 6); spread("Little", 14)
    reach([bn("Thumb", 1), bn("Thumb", 2), bn("Thumb", 3)], lambda: tip("Thumb"), tip("Index"))

# ---------- 렌더 설정 ----------
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 16
sc.cycles.device = "CPU"
sc.render.resolution_x = sc.render.resolution_y = 480
sc.render.film_transparent = False
world = bpy.data.worlds.new("w"); sc.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.93, 0.95, 0.98, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
for o in bpy.data.objects:
    if o.name == "Icosphere": o.hide_render = True
sc.view_settings.view_transform = "Standard"
# 수어 가독성: 평면(unlit) 셰이딩은 손가락 겹침이 안 보이므로 PoC에서는 음영 있는 재질로 바꾼다
for m in bpy.data.materials:
    nt = m.node_tree
    if not nt: continue
    tex = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    if "HAIR" in m.name or "EYE" in m.name or "FACE" in m.name.upper(): continue
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.6
    if tex: nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
def add_light(name, loc, energy, size=1.0):
    ld = bpy.data.lights.new(name, "AREA"); ld.energy = energy; ld.size = size
    lo = bpy.data.objects.new(name, ld); sc.collection.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (Vector((0, 0, 1.3)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
add_light("key", (1.2, -1.6, 2.2), 40, 1.5)
add_light("fill", (-1.5, -1.5, 1.4), 15, 2.0)
cam_data = bpy.data.cameras.new("cam"); cam_data.lens = 85
cam = bpy.data.objects.new("cam", cam_data); sc.collection.objects.link(cam); sc.camera = cam

def look(cam, target, offset):
    cam.location = target + offset
    d = (target - cam.location)
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

def render(path):
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)

W = arm.matrix_world
for name, fn in HANDSHAPES.items():
    reset(); raise_arm(); fn()
    c = W @ ((head(bn("Middle", 1)) + head(f"J_Bip_{S}_Hand")) / 2)
    look(cam, c, Vector((0.02, -0.38, 0.02)))
    render(os.path.join(OUT, f"hand_{name}.png"))
    look(cam, c, Vector((-0.30, -0.22, 0.04)))
    render(os.path.join(OUT, f"hand_{name}_side.png"))

# ---------- 표정 ----------
reset()
face = bpy.data.objects["Face"]
keys = face.data.shape_keys.key_blocks
EXPR = {
    "neutral": {},
    "yn_question_brow_up": {"Face_Blendshape.Fcl_BRW_Surprised": 1.0, "Face_Blendshape.Fcl_EYE_Surprised": 0.6},
    "wh_question_brow_down": {"Face_Blendshape.Fcl_BRW_Angry": 1.0, "Face_Blendshape.Fcl_EYE_Angry": 0.5},
}
hd = W @ head("J_Bip_C_Head")
for name, vals in EXPR.items():
    for k in keys: k.value = 0.0
    for k, v in vals.items():
        if k in keys: keys[k].value = v
    look(cam, hd + Vector((0, 0, 0.07)), Vector((0, -0.6, 0.0)))
    render(os.path.join(OUT, f"face_{name}.png"))
print("DONE", sorted(os.listdir(OUT)))
