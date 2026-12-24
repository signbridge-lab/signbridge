import { Link, type Href } from 'expo-router';
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View, type ViewStyle } from 'react-native';
import { colors, size } from '../theme';

// 화면 제목 + 오른쪽 설정 버튼
export function Header({ title, right }: { title: string; right?: ReactNode }) {
  return (
    <View style={styles.header}>
      <Text style={styles.h1} accessibilityRole="header">
        {title}
      </Text>
      {right}
    </View>
  );
}

export function SettingsButton() {
  return (
    <Link href="/settings" asChild>
      <Pressable style={styles.round} accessibilityRole="button" accessibilityLabel="보기 설정">
        <Text style={{ fontSize: 20 }}>⚙︎</Text>
      </Pressable>
    </Link>
  );
}

export function Button({
  label,
  onPress,
  kind = 'primary',
  style,
  disabled,
}: {
  label: string;
  onPress?: () => void;
  kind?: 'primary' | 'secondary';
  style?: ViewStyle;
  disabled?: boolean;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={({ pressed }) => [
        styles.btn,
        kind === 'primary' ? styles.btnPrimary : styles.btnSecondary,
        (pressed || disabled) && { opacity: 0.6 },
        style,
      ]}
    >
      <Text style={[styles.btnText, kind === 'primary' && { color: colors.paper }]}>{label}</Text>
    </Pressable>
  );
}

export function LinkRow({ href, children, label }: { href: Href; children: ReactNode; label: string }) {
  return (
    <Link href={href} asChild>
      <Pressable accessibilityRole="button" accessibilityLabel={label} style={styles.linkRow}>
        {children}
      </Pressable>
    </Link>
  );
}

export function Section({ title, note }: { title: string; note?: string }) {
  return (
    <View style={styles.section}>
      <Text style={styles.sectionTitle}>{title}</Text>
      {note ? <Text style={styles.sectionNote}>{note}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 12 },
  h1: { fontSize: 30, fontWeight: '700', color: colors.ink },
  round: {
    width: size.touch,
    height: size.touch,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btn: { minHeight: size.button, borderRadius: 14, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 20 },
  btnPrimary: { backgroundColor: colors.ink },
  btnSecondary: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  btnText: { fontSize: 17, fontWeight: '600', color: colors.ink },
  linkRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 12, minHeight: size.touch, gap: 14 },
  section: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginTop: 24, marginBottom: 8 },
  sectionTitle: { fontSize: 19, fontWeight: '700', color: colors.ink },
  sectionNote: { fontSize: 14, color: colors.sub },
});
