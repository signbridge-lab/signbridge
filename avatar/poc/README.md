# 3D 아바타 PoC 1단계 (2주차 준비)

목표: 고른 VRM 아바타가 수어에 필요한 **손가락 뼈 30개**와 **표정**을 갖고 있는지 확인하고, Blender에서 손 모양과 표정을 실제로 만들어 렌더링해 본다. 근거: 지침서 6.5(2주차 손 모양 5개·표정 3개 PoC), 6.7-1~3.

## 결과 (2026-12-08, 샘플 아바타)

![손 모양 4개와 표정 3개](results/day1_handshapes_faces.png)

- 아바타: pixiv의 VRM 1.0 샘플 `VRM1_Constraint_Twist_Sample.vrm` (VRoid 계열). VRM 메타 기준 수정·재배포·법인 상업 이용 허용, 크레딧 불필요. 모델 파일은 레포에 올리지 않는다(아래 받는 법).
- 검사 결과: 손가락 뼈 30/30, 몸 뼈 모두 있음, **ARKit 표정 0/52** (VRoid 기본 표정 57개만 있음). 원본 표정 재현(52개 그대로 옮기기)에는 ARKit 표정이 있는 모델(Test-Kun 등)이 필요하다.
- 손 모양: 5(벌림)·A(주먹)·V는 앞·옆 모두 읽힌다. F(엄지·검지 고리)는 앞에서는 고리가 보이지만 엄지 자세가 아직 어색하다. 엄지 맞대기는 관절 제한을 넣어 다시 본다.
- 표정: VRoid 기본 눈썹 표정으로 예/아니오 의문(눈썹 올림)과 wh-의문(눈썹 찌푸림)이 구분된다.

## 이번에 확인한 것 (다음 단계에 반영)

1. **평면(unlit, MToon) 셰이딩이면 손가락이 안 읽힌다.** 손가락이 겹친 부분이 한 덩어리로 보인다. 렌더용 손·몸 재질은 음영이 있는 재질(또는 외곽선)로 바꿔야 한다.
2. **손가락 굽힘 축은 손가락마다 한 번만 정한다(경첩 관절).** 마디마다 축을 새로 계산하면 이미 굽은 손가락에서 축이 뒤틀려 손가락이 옆으로 꺾인다. 기술조사 3.3의 "관절별 자유도 제한"이 실제로 필요했다.
3. glTF로만 가져오면 뼈 축이 제각각이라, 회전을 뼈 로컬 축이 아니라 월드 기준(손바닥 좌표계)으로 계산했다. 실제 리타기팅도 같은 방식으로 간다.

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `inspect_vrm.py` | .vrm 파일 검사(손가락 뼈 30개, 몸 뼈, ARKit 52, 이용 조건). Blender 없이 파이썬 표준 라이브러리만 사용 |
| `pose_test.py` | Blender(bpy)로 손 모양 4개·표정 3개를 만들고 Cycles로 렌더링 |

## 실행

```bash
# 1) 모델 받기 (레포에 올리지 않음)
mkdir -p avatar/models
curl -L -o avatar/models/sample.vrm \
  https://raw.githubusercontent.com/pixiv/three-vrm/dev/packages/three-vrm/examples/models/VRM1_Constraint_Twist_Sample.vrm

# 2) 검사
python3 avatar/poc/inspect_vrm.py avatar/models/sample.vrm

# 3) 렌더 (glTF 가져오기는 .glb 확장자를 기대하므로 복사)
cp avatar/models/sample.vrm avatar/models/sample.glb
blender -b -P avatar/poc/pose_test.py -- avatar/models/sample.glb avatar/poc/out
# Blender 없이: pip install bpy==5.2.5 (Python 3.13) 후 python avatar/poc/pose_test.py avatar/models/sample.glb avatar/poc/out
```

## 다음 단계

- ARKit 52 표정이 있는 Test-Kun(BOOTH, 퍼블릭 도메인) 받아서 같은 검사·렌더
- 웹캠으로 손 모양 클립 찍기 → MediaPipe Holistic 추출 → 이 스크립트의 손가락 회전 계산을 키포인트 입력으로 바꾸기 (02_2주차_PoC_계획 화·수요일)
- 엄지 관절 제한, 손목 비틀림을 아래팔로 나누기
