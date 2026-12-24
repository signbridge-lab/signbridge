import Constants from 'expo-constants';
import { Platform } from 'react-native';

// 영상 주소 만들기.
// - 서버 연결 시: EXPO_PUBLIC_MEDIA_URL(예: https://api.example.com/media)
// - 가짜 데이터: app/public/mock-media/ 를 개발 서버가 그대로 내려준다.
//   웹은 같은 주소, 휴대폰(Expo Go)은 개발 서버 주소(hostUri)를 붙인다.
export function mediaUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  const base = process.env.EXPO_PUBLIC_MEDIA_URL;
  if (base) return `${base.replace(/\/$/, '')}/${path.replace(/^\//, '')}`;
  if (Platform.OS === 'web') return `/${path.replace(/^\//, '')}`;
  const host = Constants.expoConfig?.hostUri;
  return host ? `http://${host}/${path.replace(/^\//, '')}` : path;
}
