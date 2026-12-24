import { Link } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { BookCover } from '../../components/BookCover';
import { Header, SettingsButton } from '../../components/ui';
import { isKiosk } from '../../lib/kiosk';
import { useAsync } from '../../lib/useAsync';
import { colors, size } from '../../theme';

const filters = [
  { key: 'all', label: '전체' },
  { key: 'classic', label: '세계 명작' },
  { key: 'folk', label: '전래동화' },
] as const;

// 시안 A1: 동화 서가
export default function Library() {
  const { data: books, loading } = useAsync(() => api.listBooks(), []);
  const [filter, setFilter] = useState<(typeof filters)[number]['key']>('all');
  const { width } = useWindowDimensions();
  const columns = width >= 1000 ? 5 : width >= 700 ? 4 : 2;
  const gap = 16;
  const cardW = (Math.min(width, 1200) - 40 - gap * (columns - 1)) / columns;

  const shown = (books ?? []).filter((b) => filter === 'all' || b.category === filter);
  const continueBook = books?.[0];

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Header title={isKiosk ? '수어로 읽는 동화' : '동화'} right={isKiosk ? null : <SettingsButton />} />

        {continueBook && !isKiosk && (
          <Link href={`/book/${continueBook.id}`} asChild>
            <Pressable style={styles.continue} accessibilityRole="button" accessibilityLabel={`${continueBook.titleKo} 이어 보기`}>
              <View style={{ width: 56 }}>
                <BookCover book={continueBook} height={72} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.contTitle}>{continueBook.titleKo}</Text>
                <Text style={styles.contSub}>이어 보기 · 1 / {continueBook.pageCount}쪽</Text>
              </View>
              <View style={styles.play}>
                <Text style={{ color: colors.paper, fontSize: 18 }}>▶</Text>
              </View>
            </Pressable>
          </Link>
        )}

        <View style={styles.filters}>
          {filters.map((f) => (
            <Pressable
              key={f.key}
              onPress={() => setFilter(f.key)}
              accessibilityRole="button"
              accessibilityState={{ selected: filter === f.key }}
              style={[styles.filter, filter === f.key && styles.filterOn]}
            >
              <Text style={[styles.filterText, filter === f.key && { color: colors.paper }]}>{f.label}</Text>
            </Pressable>
          ))}
        </View>

        {loading && <Text style={styles.contSub}>불러오는 중…</Text>}

        <View style={[styles.grid, { gap }]}>
          {shown.map((b) => (
            <Link key={b.id} href={`/book/${b.id}`} asChild>
              <Pressable style={{ width: cardW }} accessibilityRole="button" accessibilityLabel={`${b.titleKo}, ${b.pageCount}쪽`}>
                <BookCover book={b} height={cardW * 1.25} />
                <Text style={styles.bookTitle}>{b.titleKo}</Text>
                <Text style={styles.bookSub}>{b.pageCount}쪽 · 바로 재생</Text>
              </Pressable>
            </Link>
          ))}
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, paddingBottom: 40, maxWidth: 1200, width: '100%', alignSelf: 'center' },
  continue: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    padding: 12,
    borderRadius: size.radius,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.line,
  },
  contTitle: { fontSize: 18, fontWeight: '700', color: colors.ink },
  contSub: { fontSize: 14, color: colors.sub, marginTop: 4 },
  play: { width: size.touch, height: size.touch, borderRadius: 999, backgroundColor: colors.ink, alignItems: 'center', justifyContent: 'center' },
  filters: { flexDirection: 'row', gap: 8, marginVertical: 18 },
  filter: { minHeight: 40, paddingHorizontal: 16, borderRadius: 999, borderWidth: 1, borderColor: colors.line, justifyContent: 'center' },
  filterOn: { backgroundColor: colors.ink, borderColor: colors.ink },
  filterText: { fontSize: 15, fontWeight: '600', color: colors.ink },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  bookTitle: { fontSize: 17, fontWeight: '700', color: colors.ink, marginTop: 10 },
  bookSub: { fontSize: 13, color: colors.sub, marginTop: 2 },
});
