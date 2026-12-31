"""색과 조명. 옷 메시를 따로 두지 않고 몸의 자리(T자세 좌표)로 색을 나눈다.

메인 아바타 = 수어 통역사 복장 (남색 긴소매, 검정 바지, 짙은 갈색 머리). 색은 선형 값이다.
"""

SKIN = (0.66, 0.375, 0.255)
BACKGROUND = (0.43, 0.43, 0.45)

# quad_material 번호 → (색, 반짝임)
MATERIALS = {
    0: (SKIN, 0.0),  # 몸 전체. 옷과 머리카락은 아래 셰이더가 자리로 나눈다
    1: ((0.66, 0.655, 0.70), 0.55),  # 흰자
    2: ((0.075, 0.035, 0.016), 0.7),  # 홍채
    3: ((0.012, 0.011, 0.016), 0.7),  # 눈동자
    4: ((0.040, 0.021, 0.013), 0.0),  # 눈썹
    5: ((0.045, 0.012, 0.012), 0.0),  # 입안
    6: ((0.80, 0.79, 0.82), 0.25),  # 이
    7: ((0.42, 0.13, 0.12), 0.1),  # 혀
    8: ((0.47, 0.215, 0.165), 0.03),  # 입술
}

DEPTH_VERTEX = """#version 330
uniform mat4 camera; in vec3 position;
void main() { gl_Position = camera * vec4(position, 1); }"""

DEPTH_FRAGMENT = """#version 330
void main() {}"""

VERTEX = """#version 330
uniform mat4 camera;
in vec3 position; in vec3 normal; in vec3 rest;
out vec3 at; out vec3 facing; out vec3 rest_at;
void main() {
    at = position; facing = normal; rest_at = rest;
    gl_Position = camera * vec4(position, 1);
}"""

FRAGMENT = """#version 330
in vec3 at; in vec3 facing; in vec3 rest_at;
out vec4 color;
uniform vec3 eye; uniform vec3 key_light; uniform vec3 base; uniform float gloss;
uniform bool body; uniform mat4 light_camera; uniform sampler2DShadow shadow_map;

const vec3 TOP = vec3(.020, .028, .058), BOTTOM = vec3(.016, .016, .020);
const vec3 HAIR = vec3(.034, .017, .010), SHOE = vec3(.010, .010, .011);
const float HEM = 1.010, CUFF = .096, SLEEVE = .680, COLLAR_BOTTOM = 1.36;
const float SHIRT_TOP = 1.525, HAIRLINE = 1.703, CLOTH_GLOSS = .2;
const vec3 NAIL = vec3(.86, .56, .47), NAIL_EDGE = vec3(.40, .19, .13);
uniform vec3 nail_at[5]; uniform vec3 nail_along[5];  // 엄지부터. 쉬는 자세의 오른손 좌표
const vec3 COLLAR = vec3(.074, .0660, -.004);  // 목둘레 타원: 반지름 x, y, 중심 y

float edge(float distance, float width) {  // 경계를 한 픽셀 너비로 부드럽게
    return smoothstep(-.7 * width, .7 * width, distance);
}

float cloth = 0.;
vec3 dress(vec3 p, vec3 skin) {
    vec3 w = max(fwidth(p), vec3(1e-5));
    float x = abs(p.x);
    vec2 c = vec2(x / COLLAR.x, (p.y - COLLAR.z) / COLLAR.y);
    float inside = 1. - length(c);
    float neck = edge(inside, max(fwidth(inside), 1e-4)) * step(COLLAR_BOTTOM, p.z);
    float top = edge(p.z - HEM, w.z) * step(p.z, SHIRT_TOP) * edge(SLEEVE - x, w.x);
    top *= 1. - neck;
    float leg = step(p.z, HEM + w.z) * step(x, .5);
    // 구레나룻, 귀 위, 귀 뒤에서 목덜미로 이어지는 머리 선
    float hairline = HAIRLINE - .047 * smoothstep(0., 1., (p.y - .062) / -.056)
        + .022 * smoothstep(0., 1., (p.y - .008) / -.020)
        - .102 * smoothstep(0., 1., (p.y + .040) / -.026);
    float hair = p.z - hairline;
    vec3 c_ = mix(skin, SHOE, leg);
    c_ = mix(c_, BOTTOM, leg * edge(p.z - CUFF, w.z));
    c_ = mix(c_, TOP, top);
    cloth = max(top, leg);
    return mix(c_, HAIR, edge(hair, max(fwidth(hair), 1e-5)));
}

vec3 nails(vec3 p, vec3 skin) {  // 손톱: 손끝이 어느 쪽을 보는지 작은 화면에서도 보이게 한다
    vec3 q = vec3(abs(p.x), p.yz);
    float nearest = 9.;
    for (int i = 0; i < 5; i++) {
        vec3 along = nail_along[i];
        vec3 back = i == 0 ? vec3(0., .45, .89) : vec3(0., 0., 1.);
        back = normalize(back - along * dot(back, along));
        vec3 d = q - nail_at[i];
        vec2 size = i == 0 ? vec2(.0080, .0064) : vec2(.0066, i < 4 ? .0050 : .0042);
        vec2 e = abs(vec2(dot(d, along), dot(d, cross(along, back)))) / size;
        float r = pow(pow(e.x, 3.) + pow(e.y, 2.6), .36);
        if (dot(d, back) > .0008) nearest = min(nearest, r);
    }
    float w = max(fwidth(nearest), 1e-4);
    vec3 painted = mix(NAIL, NAIL_EDGE, smoothstep(.80 - w, .92, nearest));
    return mix(painted, skin, edge(nearest - 1.08, w));
}

float shadow(vec3 n) {
    vec4 l = light_camera * vec4(at + n * .004, 1);
    vec3 u = l.xyz / l.w * .5 + .5;
    vec2 texel = 2.6 / vec2(textureSize(shadow_map, 0));
    float sum = 0.;
    for (int i = -1; i <= 1; i++)
        for (int j = -1; j <= 1; j++)
            sum += texture(shadow_map, vec3(u.xy + vec2(i, j) * texel, u.z - .0012));
    return sum / 9.;
}

void main() {
    vec3 n = normalize(facing), view = normalize(eye - at);
    if (dot(n, view) < 0.) n = -n;
    float lit = shadow(n);
    float key = max(dot(n, key_light), 0.) * lit;
    vec3 fill_from = normalize(vec3(-.80, .42, .22));
    vec3 rim_from = normalize(vec3(.55, -.65, .5));
    float fill = pow(clamp((dot(n, fill_from) + .25) / 1.25, 0., 1.), 1.6);
    float rim = pow(1. - max(dot(n, view), 0.), 2.6);
    rim *= .25 + .8 * max(dot(n, rim_from), 0.);
    float half_way = max(dot(n, normalize(key_light + view)), 0.);
    vec3 paint = body ? nails(rest_at, dress(rest_at, base)) : base;
    float shine = pow(half_way, 38.) * lit * .10 * mix(1., CLOTH_GLOSS, cloth);
    vec3 light = vec3(.30, .30, .33) * (.55 + .6 * (.5 + .5 * n.z)) * (.72 + .28 * lit);
    light += vec3(1.32, 1.28, 1.24) * key * .95;
    light += vec3(.42, .40, .52) * fill * .95 + vec3(.62, .60, .72) * rim;
    vec3 result = paint * light * .60 + shine * .8;
    vec3 window = normalize(normalize(vec3(-.25, .85, .55)) + view);
    result += gloss * (pow(max(dot(n, window), 0.), 260.) * .9 + pow(half_way, 90.) * .25);
    color = vec4(pow(result, vec3(1. / 2.2)), 1.);
}"""
