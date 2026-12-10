import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { SignVideo } from '../../components/SignVideo';
import { useSettings } from '../../lib/settings';
import { useAsync } from '../../lib/useAsync';
import { colors, size } from '../../theme';

// 시안 C3: 동요 재생. 가사 한 줄 = 수어 영상 하나. 줄이 끝나면 다음 줄로 이어 간다.
export default function SongPlayer() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data: song } = useAsync(() => api.getSong(id), [id]);
  const { settings } = useSettings();
  const [line, setLine] = useState(0);
  const [playing, setPlaying] = useState(true);

  const lines = song?.lines ?? [];
  const cur = lines[line];

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={{ flex: 1 }}>
        {cur ? (
          <SignVideo
            key={`${id}-${line}`}
            url={cur.videoUrl}
            gloss={cur.gloss}
            playing={playing}
            showGloss={settings.showGloss}
            onEnd={() => (line < lines.length - 1 ? setLine(line + 1) : setPlaying(false))}
          />
        ) : null}
        <Pressable
          onPress={() => (router.canGoBack() ? router.back() : router.replace('/songs'))}
          style={styles.back}
          accessibilityRole="button"
          accessibilityLabel="동요 목록으로"
        >
          <Text style={{ color: colors.paper, fontSize: 22 }}>‹</Text>
        </Pressable>
      </View>

      <View style={styles.panel}>
        <View style={styles.now}>
          <Pressable
            onPress={() => setPlaying((p) => !p)}
            style={styles.play}
            accessibilityRole="button"
            accessibilityLabel={playing ? '일시 정지' : '재생'}
          >
            <Text style={{ color: colors.paper, fontSize: 18 }}>{playing ? '❚❚' : '▶'}</Text>
          </Pressable>
          <View style={{ flex: 1 }}>
            <Text style={styles.title}>{song?.titleKo}</Text>
            <View style={styles.bar}>
              <View style={[styles.barFill, { width: `${lines.length ? ((line + 1) / lines.length) * 100 : 0}%` }]} />
            </View>
          </View>
        </View>
        <ScrollView>
          {lines.map((l, i) => (
            <Pressable
              key={i}
              onPress={() => {
                setLine(i);
                setPlaying(true);
              }}
              style={[styles.line, i === line && styles.lineNow]}
              accessibilityRole="button"
              accessibilityLabel={`가사: ${l.text}`}
            >
              <Text style={styles.time}>{`00:${String(l.t).padStart(2, '0')}`}</Text>
              <View style={{ flex: 1 }}>
                <Text style={[styles.lyric, { fontSize: size.body * settings.fontScale }]}>{l.text}</Text>
                {settings.showGloss && <Text style={styles.gloss}>{l.gloss.join('  ')}</Text>}
              </View>
            </Pressable>
          ))}
        </ScrollView>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.stage },
  panel: { flex: 1, backgroundColor: colors.paper },
  now: { flexDirection: 'row', alignItems: 'center', gap: 14, padding: 16 },
  play: { width: size.touch + 4, height: size.touch + 4, borderRadius: 999, backgroundColor: colors.ink, alignItems: 'center', justifyContent: 'center' },
  title: { fontSize: 17, fontWeight: '700', color: colors.ink },
  bar: { height: 4, backgroundColor: colors.line, borderRadius: 2, marginTop: 8 },
  barFill: { height: 4, backgroundColor: colors.ink, borderRadius: 2 },
  line: { flexDirection: 'row', gap: 14, paddingVertical: 14, paddingHorizontal: 16, borderBottomWidth: 1, borderBottomColor: colors.line },
  lineNow: { backgroundColor: colors.card, borderLeftWidth: 3, borderLeftColor: colors.signal },
  time: { fontFamily: 'monospace', fontSize: 13, color: colors.sub, marginTop: 3 },
  lyric: { color: colors.ink },
  gloss: { fontFamily: 'monospace', fontSize: 13, color: colors.sub, marginTop: 6, letterSpacing: 1 },
  back: {
    position: 'absolute',
    top: 16,
    left: 16,
    width: size.touch,
    height: size.touch,
    borderRadius: 999,
    backgroundColor: 'rgba(0,0,0,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
  },
});
