import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { SignVideo } from '../../components/SignVideo';
import { Button } from '../../components/ui';
import { useSettings } from '../../lib/settings';
import { useAsync } from '../../lib/useAsync';
import { colors, size } from '../../theme';

// 시안 A2(세로)·A3(가로): 책 읽기. 페이지마다 미리 렌더링한 수어 영상을 틀고,
// 다 끝나면(책장 자동 넘김 켜짐) 다음 쪽으로 넘어간다.
export default function Reader() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data: book } = useAsync(() => api.getBook(id), [id]);
  const { data: pages } = useAsync(() => api.getPages(id), [id]);
  const { settings } = useSettings();
  const { width, height } = useWindowDimensions();
  const landscape = width > height;

  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [finished, setFinished] = useState(false);

  const total = pages?.length ?? 0;
  const page = pages?.[index];

  useEffect(() => setFinished(false), [index]);

  const go = (next: number) => {
    if (next < 0 || next >= total) return;
    setIndex(next);
    setPlaying(true);
  };

  const onEnd = () => {
    if (settings.autoTurn && index < total - 1) setTimeout(() => go(index + 1), 600);
    else if (index === total - 1) setFinished(true);
  };

  const goBack = () => (router.canGoBack() ? router.back() : router.replace('/'));

  const video = page ? (
    <SignVideo
      key={`${id}-${page.pageNo}`}
      url={page.videoUrl}
      gloss={page.gloss}
      playing={playing}
      onEnd={onEnd}
      showGloss={settings.showGloss}
    />
  ) : (
    <View style={{ flex: 1, backgroundColor: colors.stage }} />
  );

  const fs = size.body * settings.fontScale;

  const panel = (
    <View style={[styles.panel, landscape && { flex: 1, paddingTop: 72 }]}>
      <View style={styles.titleRow}>
        <Text style={styles.bookTitle}>{book?.titleKo ?? ''}</Text>
        <Text style={styles.pageNo}>
          {index + 1} / {total}쪽
        </Text>
      </View>

      <View style={styles.pageCard} accessibilityLiveRegion="polite">
        <Text style={[styles.pageText, { fontSize: fs * 1.2, lineHeight: fs * 1.75 }]}>{page?.text ?? ''}</Text>
      </View>

      <View style={styles.dots} accessibilityElementsHidden>
        {Array.from({ length: total }).map((_, i) => (
          <View key={i} style={[styles.dot, i < index && styles.dotDone, i === index && styles.dotNow]} />
        ))}
      </View>

      {finished ? (
        <View style={styles.controls}>
          <Button label="처음부터" kind="secondary" style={{ flex: 1 }} onPress={() => go(0)} />
          <Button label="다른 책 고르기" style={{ flex: 1 }} onPress={goBack} />
        </View>
      ) : (
        <View style={styles.controls}>
          <Button label="‹ 이전 쪽" kind="secondary" style={{ flex: 1 }} onPress={() => go(index - 1)} disabled={index === 0} />
          <Pressable
            onPress={() => setPlaying((p) => !p)}
            style={styles.playBtn}
            accessibilityRole="button"
            accessibilityLabel={playing ? '일시 정지' : '재생'}
          >
            <Text style={{ color: colors.paper, fontSize: 20 }}>{playing ? '❚❚' : '▶'}</Text>
          </Pressable>
          <Button label="다음 쪽 ›" kind="secondary" style={{ flex: 1 }} onPress={() => go(index + 1)} disabled={index >= total - 1} />
        </View>
      )}
    </View>
  );

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={[styles.body, landscape && { flexDirection: 'row' }]}>
        {landscape ? (
          <>
            {panel}
            <View style={{ flex: settings.largeAvatar ? 1.4 : 1 }}>{video}</View>
          </>
        ) : (
          <>
            <View style={{ flex: settings.largeAvatar ? 1.3 : 1 }}>{video}</View>
            {panel}
          </>
        )}
      </View>
      <Pressable onPress={goBack} style={[styles.back, landscape && { top: 12 }]} accessibilityRole="button" accessibilityLabel="서가로 돌아가기">
        <Text style={{ color: colors.paper, fontSize: 22 }}>‹</Text>
      </Pressable>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.stage },
  body: { flex: 1, backgroundColor: colors.paper },
  panel: { padding: 20, gap: 14, backgroundColor: colors.paper, justifyContent: 'center' },
  titleRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  bookTitle: { fontSize: 18, fontWeight: '700', color: colors.ink },
  pageNo: { fontSize: 14, color: colors.sub },
  pageCard: {
    backgroundColor: colors.card,
    borderRadius: size.radius,
    padding: 20,
    minHeight: 120,
    justifyContent: 'center',
    shadowColor: '#000',
    shadowOpacity: 0.08,
    shadowRadius: 12,
    elevation: 2,
  },
  pageText: { fontFamily: 'serif', color: colors.ink },
  dots: { flexDirection: 'row', justifyContent: 'center', gap: 6 },
  dot: { width: 8, height: 8, borderRadius: 4, backgroundColor: colors.line },
  dotDone: { backgroundColor: colors.ink },
  dotNow: { width: 22, backgroundColor: colors.signal },
  controls: { flexDirection: 'row', gap: 12, alignItems: 'center' },
  playBtn: { width: 60, height: 60, borderRadius: 999, backgroundColor: colors.ink, alignItems: 'center', justifyContent: 'center' },
  back: {
    position: 'absolute',
    top: 52,
    left: 16,
    width: size.touch,
    height: size.touch,
    borderRadius: 999,
    backgroundColor: 'rgba(0,0,0,0.45)',
    alignItems: 'center',
    justifyContent: 'center',
  },
});
