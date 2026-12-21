# app/ — 모바일 앱 (+ 라즈베리파이 키오스크)

- 담당: 김형준
- 하는 일: Expo(React Native, TypeScript) 앱: 동화 서가, 책 읽기, 나만의 책, 동요, 파일 올리기, 재생
- 지침: [docs/guides/05-avatar-pm.md](../docs/guides/05-avatar-pm.md), 화면 시안: [docs/design/app-screens.html](../docs/design/app-screens.html)
- 규칙: 앱은 서버가 렌더링한 영상만 재생한다. 3D 렌더링은 서버(Blender)가 한다.

## 지금 되는 것 (1차 프로토타입 뼈대, 가짜 데이터)

| 화면 | 파일 | 상태 |
| --- | --- | --- |
| 동화 서가 (시안 A1) | `src/app/(tabs)/index.tsx` | 가짜 동화 4권, 분류 필터 |
| 책 읽기 (A2 세로 · A3 가로) | `src/app/book/[id].tsx` | 쪽마다 수어 영상, 끝나면 자동 넘김, 이전·다음·일시 정지 |
| 동요 (C1) | `src/app/(tabs)/songs.tsx` | 유튜브 링크 확인 후 처리 중 화면으로, 예시 동요 2곡, 파일 올리기 링크 |
| 동요 재생 (C3) | `src/app/song/[id].tsx` | 가사 한 줄 = 영상 하나, 줄 누르면 그 줄부터 |
| 나만의 책 (B1) | `src/app/(tabs)/my-books.tsx` | 책 이름 넣고 만들기 → 처리 중 화면, 예시로 만든 책 1권 |
| 처리 중 (B2·C2, 지연 스트리밍) | `src/app/make/[id].tsx` | 단계별 진행, "약 N초 뒤 시작", 첫 영상 준비되면 바로 보기 (가짜 작업은 약 24초) |
| 파일 올리기 | `src/app/upload.tsx` | 자막(SRT·VTT)·오디오(MP3·WAV·M4A) 고르기, 50MB 제한, 처리 중 화면으로 |
| 보기 설정 (D1) | `src/app/settings.tsx` | 수어 속도·글자 크기·글로스·자동 넘김·아바타 크게, 기기에 저장 |

- 데이터는 `src/data/mock.ts`, 서버 연결 지점은 `src/api/client.ts` 하나다. `EXPO_PUBLIC_API_URL`을 넣으면 가짜 데이터 대신 서버를 부른다. 필요한 서버 API는 [API.md](API.md)에 제안으로 정리했다(신경호와 합의 필요).
- 영상은 아직 그 문장의 수어가 아니다. 새 아동 아바타로 렌더링한 낱말 샘플 5개(감사·커피·우유·춥다·자다)를 쪽마다 돌려 쓴다.

## 실행

```bash
cd app
npm install
npx expo start        # 휴대폰의 Expo Go 앱으로 QR 찍기 (같은 와이파이)
npm run web           # 브라우저로 보기
npm run typecheck     # 타입 검사
```

### 가짜 수어 영상 넣기

영상 파일은 저장소에 올리지 않는다(`.gitignore`). `app/public/mock-media/`에 아래 6개를 넣는다. 파일은 김형준에게 받는다. 없으면 영상 자리에 "영상을 불러오지 못했어요"만 나오고 나머지는 그대로 동작한다.

- `sign-thanks.mp4`, `sign-coffee.mp4`, `sign-milk.mp4`, `sign-cold.mp4`, `sign-sleep.mp4` (480×480, H.264, 소리 없음)
- `poster.jpg`

## 라즈베리파이 키오스크 모드

도서관에 두는 공용 수어 읽기 거치대용이다. 같은 코드를 웹으로 빌드해 Pi의 Chromium을 전체 화면으로 띄운다.

- 키오스크 모드에서는 **서가와 책 읽기만** 보인다. 하단 탭·동요·나만의 책·설정은 숨긴다.
- 켜는 법: 주소 끝에 `?kiosk=1` (예: `npm run web` 후 `http://localhost:8081/?kiosk=1`, 한 번 켜면 그 창에서는 계속 유지). 맥·리눅스에서는 `EXPO_PUBLIC_KIOSK=1`로 빌드해도 된다(윈도우 명령 프롬프트는 `set EXPO_PUBLIC_KIOSK=1` 후 빌드).
- 화면은 7인치 디스플레이(800×480 가로) 기준으로 확인했다. 가로 화면이면 책과 아바타가 나란히 나온다.

```bash
# 개발 PC에서 웹 빌드
cd app && EXPO_PUBLIC_KIOSK=1 npx expo export --platform web
cp -r public/mock-media dist/   # 가짜 영상도 같이 (현재 export가 mp4를 빠뜨리는 경우가 있음)
# dist/ 폴더를 Pi로 복사한 뒤 Pi에서
cd dist && python3 -m http.server 8080
chromium-browser --kiosk --autoplay-policy=no-user-gesture-required http://localhost:8080/
```

- **아직 확인 안 한 것**: Pi 4(램 2GB)의 Chromium에서 영상이 끊김 없이 나오는지. Pi용 영상은 480p 이하로 받는 것을 전제로 한다. 안 되면 Pi는 브라우저 대신 가벼운 영상 플레이어로 바꾸는 대안을 쓴다.
- 새로 고침하면 `/book/...` 주소에서 404가 날 수 있다(`http.server`가 SPA 주소를 모름). 키오스크는 항상 `/`에서 시작한다.

## 날짜별 할 일 (지침서 1.11)

- [x] 12/11: Expo 뼈대, 가짜 데이터로 서가·책 읽기·동요·설정, 키오스크 모드
- [ ] 1/4~1/8: 안드로이드 폰에서 Expo Go 확인, APK 설치(EAS Build), **Pi 4에서 샘플 영상 재생 확인**
- [ ] 1/11~1/15: 가짜 데이터로 서가·책 읽기·동요 화면 다듬기
- [ ] 1/18~1/22: 1차 프로토타입: 노트북 서버의 라이브러리·동요 링크 API 연결, 동화 1권 + 동요 1곡을 진짜 수어 영상으로
- [ ] 1/25~1/29: 파일 올리기(자막·오디오)·나만의 책 저장 API 연결
- [ ] 2/1~2/5: 나만의 책, 지연 스트리밍(다음 문장 미리 받기), 접근성 점검
