import { StyleSheet, Text, View } from 'react-native';
import type { Book } from '../data/types';

// 표지는 평면 도형으로만 그린다(실제 삽화는 저작권 문제로 쓰지 않음).
export function BookCover({ book, height = 220 }: { book: Book; height?: number }) {
  const { bg, fg, motif } = book.cover;
  return (
    <View style={[styles.cover, { backgroundColor: bg, height }]}>
      <View style={styles.art}>
        {motif === 'houses' && (
          <View style={styles.row}>
            {[0.9, 1.15, 1].map((s, i) => (
              <View key={i} style={{ alignItems: 'center', marginHorizontal: 3 }}>
                <View style={[styles.roof, { borderBottomColor: i === 1 ? '#8A5A44' : fg, transform: [{ scale: s }] }]} />
                <View style={{ width: 34 * s, height: 30 * s, backgroundColor: i === 1 ? '#8A5A44' : fg }} />
              </View>
            ))}
          </View>
        )}
        {motif === 'sun-moon' && <View style={[styles.circle, { backgroundColor: '#F4E4C1' }]} />}
        {motif === 'hare' && (
          <View style={{ alignItems: 'center' }}>
            <View style={[styles.circle, { backgroundColor: '#F2D27A', width: 44, height: 44, alignSelf: 'flex-end' }]} />
            <View style={styles.hill} />
          </View>
        )}
        {motif === 'bird' && <View style={[styles.circle, { backgroundColor: fg, width: 60, height: 60, borderTopRightRadius: 6 }]} />}
        {(motif === 'forest' || motif === 'star') && <View style={[styles.circle, { backgroundColor: fg }]} />}
      </View>
      {height >= 100 && (
        <Text style={[styles.title, { color: fg }]} numberOfLines={2}>
          {book.title}
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  cover: { borderRadius: 6, overflow: 'hidden', justifyContent: 'space-between', padding: 14 },
  art: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  row: { flexDirection: 'row', alignItems: 'flex-end' },
  roof: {
    width: 0,
    height: 0,
    borderLeftWidth: 20,
    borderRightWidth: 20,
    borderBottomWidth: 18,
    borderLeftColor: 'transparent',
    borderRightColor: 'transparent',
  },
  circle: { width: 70, height: 70, borderRadius: 999 },
  hill: { width: 120, height: 50, backgroundColor: '#3E5A3A', borderTopLeftRadius: 60, borderTopRightRadius: 60, marginTop: 8 },
  title: { fontSize: 15, fontWeight: '600', fontFamily: 'serif' },
});
