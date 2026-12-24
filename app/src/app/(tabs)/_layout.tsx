import { Tabs } from 'expo-router/tabs';
import { Text, type ColorValue } from 'react-native';
import { isKiosk } from '../../lib/kiosk';
import { colors } from '../../theme';

const icon = (glyph: string) =>
  function TabIcon({ color }: { color: ColorValue }) {
    return <Text style={{ fontSize: 22, color }}>{glyph}</Text>;
  };

// 하단 탭: 동화 · 동요 · 나만의 책. 키오스크(Pi)에서는 탭을 숨기고 동화만 쓴다.
export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.signal,
        tabBarInactiveTintColor: colors.sub,
        tabBarLabelStyle: { fontSize: 13, fontWeight: '600' },
        tabBarStyle: isKiosk
          ? { display: 'none' }
          : { backgroundColor: colors.paper, borderTopColor: colors.line, height: 68, paddingTop: 6 },
        sceneStyle: { backgroundColor: colors.paper },
      }}
    >
      <Tabs.Screen name="index" options={{ title: '동화', tabBarIcon: icon('▤'), tabBarAccessibilityLabel: '동화 서가' }} />
      <Tabs.Screen
        name="songs"
        options={{ title: '동요', tabBarIcon: icon('♪'), href: isKiosk ? null : undefined }}
      />
      <Tabs.Screen
        name="my-books"
        options={{ title: '나만의 책', tabBarIcon: icon('◎'), href: isKiosk ? null : undefined }}
      />
    </Tabs>
  );
}
