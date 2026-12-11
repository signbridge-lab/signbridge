// 앱 시안 v3(docs/design/app-screens.html)의 색·크기 기준.
export const colors = {
  paper: '#F4F1EA', // 배경
  card: '#FBF9F4',
  ink: '#17160F', // 글자
  sub: '#6B675C', // 보조 글자
  line: '#E2DDD2',
  stage: '#1C1B18', // 아바타 무대
  signal: '#E0482A', // "지금"(현재 문장·진행·오류)에만
  done: '#2E6A4E', // 켜짐·완료
  chip: '#ECE7DC',
};

// 표지 전용 색
export const coverColors = {
  sage: '#7E9C77',
  night: '#22304A',
  rose: '#D98C7A',
  sky: '#8FB3C9',
  mustard: '#D9A441',
};

// 접근성 기준: 누르는 곳 48px 이상, 주요 버튼 56px, 본문 17px 이상
export const size = {
  touch: 48,
  button: 56,
  body: 17,
  radius: 16,
};
