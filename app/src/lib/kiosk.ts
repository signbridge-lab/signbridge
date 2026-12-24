import { Platform } from 'react-native';

// 키오스크 모드: 도서관 라즈베리파이 거치대용.
// 서가와 책 읽기만 보여 주고, 하단 탭·동요·나만의 책·설정은 숨긴다.
// 켜는 방법: 웹 주소에 ?kiosk=1 을 붙이거나, EXPO_PUBLIC_KIOSK=1 로 빌드한다.
function detect(): boolean {
  if (process.env.EXPO_PUBLIC_KIOSK === '1') return true;
  if (Platform.OS === 'web' && typeof window !== 'undefined') {
    const params = new URLSearchParams(window.location.search);
    if (params.get('kiosk') === '1') {
      window.sessionStorage?.setItem('kiosk', '1');
      return true;
    }
    return window.sessionStorage?.getItem('kiosk') === '1';
  }
  return false;
}

export const isKiosk = detect();
