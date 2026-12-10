import { useEvent, useEventListener } from 'expo';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { mediaUrl } from '../lib/media';
import { useSettings } from '../lib/settings';
import { colors } from '../theme';

interface Props {
  url: string | null; // 수어 영상 경로. 없으면 "준비 중" 표시
  gloss: string[];
  playing: boolean;
  onEnd?: () => void;
  showGloss?: boolean;
}

// 아바타 수어 영상 + 글로스 칩.
// 부모가 key로 문장(페이지)마다 새로 만들어 영상을 바꾼다.
export function SignVideo({ url, gloss, playing, onEnd, showGloss = true }: Props) {
  const { settings } = useSettings();
  const player = useVideoPlayer(url ? mediaUrl(url) : null, (p) => {
    p.muted = true; // 수어 영상은 소리가 필요 없고, 웹 자동 재생도 음소거여야 된다
    p.loop = false;
    p.playbackRate = settings.speed;
  });

  const { status } = useEvent(player, 'statusChange', { status: player.status });
  useEventListener(player, 'playToEnd', () => onEnd?.());

  useEffect(() => {
    player.playbackRate = settings.speed;
  }, [player, settings.speed]);

  useEffect(() => {
    if (!url) return;
    if (playing) player.play();
    else player.pause();
  }, [player, playing, url]);

  // 지금 하는 단어(대략): 재생 위치를 글로스 개수로 나눠 강조. 서버가 단어별 시각을 주면 그걸 쓴다.
  const [current, setCurrent] = useState(0);
  useEffect(() => {
    const id = setInterval(() => {
      const d = player.duration;
      if (d > 0 && gloss.length) {
        setCurrent(Math.min(gloss.length - 1, Math.floor((player.currentTime / d) * gloss.length)));
      }
    }, 250);
    return () => clearInterval(id);
  }, [player, gloss.length]);

  const missing = !url || status === 'error';

  return (
    <View style={styles.stage} accessibilityLabel={`수어 영상: ${gloss.join(' ')}`}>
      {missing ? (
        <View style={styles.empty}>
          <Text style={styles.emptyText}>{url ? '영상을 불러오지 못했어요' : '수어 영상 준비 중'}</Text>
        </View>
      ) : (
        <VideoView player={player} style={styles.video} contentFit="contain" nativeControls={false} />
      )}
      {showGloss && gloss.length > 0 && (
        <View style={styles.chips}>
          {gloss.map((g, i) => (
            <Text key={`${g}-${i}`} style={[styles.chip, i === current && styles.chipNow]}>
              {g}
            </Text>
          ))}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  stage: { flex: 1, backgroundColor: colors.stage, justifyContent: 'center' },
  video: { flex: 1 },
  empty: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  emptyText: { color: '#A9A496', fontSize: 16 },
  chips: {
    position: 'absolute',
    bottom: 12,
    left: 0,
    right: 0,
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    gap: 6,
    paddingHorizontal: 12,
  },
  chip: {
    fontFamily: 'monospace',
    fontSize: 14,
    letterSpacing: 1,
    color: '#CFCABD',
    backgroundColor: 'rgba(255,255,255,0.08)',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 6,
    overflow: 'hidden',
  },
  chipNow: { backgroundColor: '#F4F1EA', color: colors.ink },
});
