import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

// 보기 설정(시안 D1). 기기에 저장해 다음에 열어도 유지한다.
export interface Settings {
  speed: 0.5 | 0.75 | 1; // 수어 속도
  fontScale: 0.9 | 1 | 1.2; // 글자 크기
  showGloss: boolean; // 글로스 보기
  autoTurn: boolean; // 책장 자동 넘김
  largeAvatar: boolean; // 아바타 크게 보기
  highContrast: boolean; // 또렷한 색
}

const defaults: Settings = {
  speed: 0.75,
  fontScale: 1,
  showGloss: true,
  autoTurn: true,
  largeAvatar: false,
  highContrast: false,
};

const KEY = 'signbridge.settings.v1';

const Ctx = createContext<{ settings: Settings; update: (p: Partial<Settings>) => void }>({
  settings: defaults,
  update: () => {},
});

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings>(defaults);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((raw) => raw && setSettings({ ...defaults, ...JSON.parse(raw) }))
      .catch(() => {});
  }, []);

  const update = (p: Partial<Settings>) =>
    setSettings((s) => {
      const next = { ...s, ...p };
      AsyncStorage.setItem(KEY, JSON.stringify(next)).catch(() => {});
      return next;
    });

  return <Ctx.Provider value={{ settings, update }}>{children}</Ctx.Provider>;
}

export const useSettings = () => useContext(Ctx);
