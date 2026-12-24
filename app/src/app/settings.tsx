import { router } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, Switch, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useSettings, type Settings } from '../lib/settings';
import { colors, size } from '../theme';

function Segmented<T extends number>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { v: T; text: string; fontSize?: number }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <View style={styles.seg} accessibilityRole="radiogroup" accessibilityLabel={label}>
      {options.map((o) => (
        <Pressable
          key={o.v}
          onPress={() => onChange(o.v)}
          accessibilityRole="radio"
          accessibilityState={{ checked: value === o.v }}
          style={[styles.segItem, value === o.v && styles.segOn]}
        >
          <Text style={[{ fontSize: o.fontSize ?? 15, color: colors.ink }, value === o.v && { color: colors.paper }]}>{o.text}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function Row({ title, sub, children }: { title: string; sub: string; children: React.ReactNode }) {
  return (
    <View style={styles.row}>
      <View style={{ flex: 1 }}>
        <Text style={styles.title}>{title}</Text>
        <Text style={styles.sub}>{sub}</Text>
      </View>
      {children}
    </View>
  );
}

// 시안 D1: 보기 설정
export default function SettingsScreen() {
  const { settings, update } = useSettings();
  const toggle = (key: keyof Settings) => (
    <Switch
      value={settings[key] as boolean}
      onValueChange={(v) => update({ [key]: v } as Partial<Settings>)}
      trackColor={{ true: colors.done, false: colors.line }}
      thumbColor="#fff"
    />
  );

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <View style={styles.top}>
        <Pressable onPress={() => router.back()} style={styles.back} accessibilityRole="button" accessibilityLabel="뒤로">
          <Text style={{ fontSize: 24 }}>‹</Text>
        </Pressable>
        <Text style={styles.h}>보기 설정</Text>
        <View style={{ width: size.touch }} />
      </View>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Row title="수어 속도" sub="천천히 보면 더 잘 보여요">
          <Segmented
            label="수어 속도"
            value={settings.speed}
            onChange={(v) => update({ speed: v })}
            options={[
              { v: 0.5, text: '0.5×' },
              { v: 0.75, text: '0.75×' },
              { v: 1, text: '1×' },
            ]}
          />
        </Row>
        <Row title="글자 크기" sub="책 글자와 가사 크기">
          <Segmented
            label="글자 크기"
            value={settings.fontScale}
            onChange={(v) => update({ fontScale: v })}
            options={[
              { v: 0.9, text: '가', fontSize: 13 },
              { v: 1, text: '가', fontSize: 17 },
              { v: 1.2, text: '가', fontSize: 22 },
            ]}
          />
        </Row>
        <Row title="글로스 보기" sub="수어 단어를 영어 대문자로 보여 줘요">
          {toggle('showGloss')}
        </Row>
        <Row title="책장 자동 넘김" sub="한 쪽을 다 읽으면 다음 쪽으로">
          {toggle('autoTurn')}
        </Row>
        <Row title="아바타 크게 보기" sub="책을 작게 하고 손과 얼굴을 크게">
          {toggle('largeAvatar')}
        </Row>
        <Row title="또렷한 색" sub="글자와 배경 대비를 더 높여요 (준비 중)">
          {toggle('highContrast')}
        </Row>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  top: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 12, paddingVertical: 6 },
  back: { width: size.touch, height: size.touch, alignItems: 'center', justifyContent: 'center' },
  h: { fontSize: 18, fontWeight: '700', color: colors.ink },
  wrap: { paddingHorizontal: 20, maxWidth: 720, width: '100%', alignSelf: 'center' },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: colors.line, minHeight: 72 },
  title: { fontSize: 17, fontWeight: '700', color: colors.ink },
  sub: { fontSize: 13, color: colors.sub, marginTop: 3 },
  seg: { flexDirection: 'row', borderWidth: 1, borderColor: colors.line, borderRadius: 10, overflow: 'hidden' },
  segItem: { minWidth: 48, minHeight: 44, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 8, backgroundColor: colors.card },
  segOn: { backgroundColor: colors.ink },
});
