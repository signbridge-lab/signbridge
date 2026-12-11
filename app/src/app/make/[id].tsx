import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { Button } from '../../components/ui';
import type { Job } from '../../data/types';
import { colors, size } from '../../theme';

const KIND_TITLE = { book: '나만의 책 만드는 중', song: '동요를 수어로 바꾸는 중', subtitle: '자막을 수어로 바꾸는 중', audio: '소리를 수어로 바꾸는 중' };

// 시안 B2·C2: 처리 중. 지연 스트리밍이라 다 끝날 때까지 기다리지 않고 첫 영상이 준비되면 바로 볼 수 있다.
export default function Making() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [job, setJob] = useState<Job | undefined>();
  const [missing, setMissing] = useState(false);

  const [netError, setNetError] = useState(false);

  useEffect(() => {
    let alive = true;
    let t: ReturnType<typeof setTimeout> | undefined;
    const tick = () =>
      api
        .getJob(id)
        .then((j) => {
          if (!alive) return;
          setNetError(false);
          if (!j) return setMissing(true);
          setJob(j);
          // 다 됐거나 실패하면 더 묻지 않는다.
          if (!j.resultHref && !j.failed) t = setTimeout(tick, 1000);
        })
        .catch(() => {
          if (!alive) return;
          // 요청 실패: 화면은 그대로 두고 안내만 띄운 뒤 조금 늦게 다시 묻는다.
          setNetError(true);
          t = setTimeout(tick, 3000);
        });
    tick();
    return () => {
      alive = false;
      if (t) clearTimeout(t);
    };
  }, [id]);

  const goBack = () => (router.canGoBack() ? router.back() : router.replace('/'));

  if (missing) {
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.wrap}>
          <Text style={styles.h1}>작업을 찾지 못했어요</Text>
          <Text style={styles.sub}>앱을 새로 열면 진행 중이던 작업이 사라질 수 있어요. 다시 시작해 주세요.</Text>
          <Button label="돌아가기" onPress={goBack} style={{ marginTop: 20 }} />
        </View>
      </SafeAreaView>
    );
  }

  const ready = !!job?.resultHref;
  const failed = job?.failed;
  const headline = failed
    ? '만들지 못했어요'
    : ready
      ? '첫 영상 준비됨'
      : !job
        ? '…'
        : job.readyIn == null
          ? '준비 시간을 계산하는 중'
          : `약 ${job.readyIn}초 뒤 시작`;
  return (
    <SafeAreaView style={styles.safe}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Button label="← 뒤로" kind="secondary" onPress={goBack} style={{ alignSelf: 'flex-start', minHeight: size.touch }} />
        <Text style={styles.h1} accessibilityRole="header">
          {job ? KIND_TITLE[job.kind] : '불러오는 중'}
        </Text>
        {job ? <Text style={styles.sub} numberOfLines={2}>{job.title}</Text> : null}

        <View style={styles.stage} accessibilityLiveRegion="polite">
          <Text style={[styles.big, failed ? { color: '#F2A48F' } : null]}>{headline}</Text>
          <Text style={styles.stageSub}>
            {failed
              ? failed
              : `방송 수어 통역처럼 조금 늦게 시작하지만, 시작하면 멈추지 않고 이어서 나와요.${job && job.delay ? ` (입력 뒤 ${job.delay}초 늦게)` : ''}`}
          </Text>
        </View>
        {netError ? (
          <Text style={styles.warn} accessibilityLiveRegion="polite">
            서버와 연결이 잠깐 끊겼어요. 다시 확인하는 중이에요.
          </Text>
        ) : null}

        <View style={{ marginTop: 20, gap: 10 }}>
          {(job?.steps ?? []).map((s, i) => {
            const state = i < job!.current ? 'done' : i === job!.current ? (failed ? 'fail' : 'now') : 'wait';
            return (
              <View key={s.key} style={styles.step} accessibilityLabel={`${s.label} ${state === 'done' ? '끝남' : state === 'now' ? '하는 중' : '기다림'}`}>
                <View style={[styles.dot, state === 'done' && { backgroundColor: colors.done }, (state === 'now' || state === 'fail') && { backgroundColor: colors.signal }]} />
                <Text style={[styles.stepText, state === 'wait' && { color: colors.sub }, state === 'now' && { fontWeight: '700' }]}>{s.label}</Text>
                <Text style={styles.stepState}>{state === 'done' ? '끝' : state === 'now' ? '하는 중' : state === 'fail' ? '실패' : ''}</Text>
              </View>
            );
          })}
        </View>

        {failed ? (
          <Button label="돌아가서 다시 하기" onPress={goBack} style={{ marginTop: 28 }} />
        ) : (
          <Button
            label={ready ? '지금 보기' : '준비되면 볼 수 있어요'}
            disabled={!ready}
            onPress={() => job?.resultHref && router.replace(job.resultHref as never)}
            style={{ marginTop: 28 }}
          />
        )}
        {api.usingMock ? <Text style={styles.note}>서버 연결 전이라 예시 결과를 보여 줘요.</Text> : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, paddingBottom: 40, maxWidth: 720, width: '100%', alignSelf: 'center' },
  h1: { fontSize: 28, fontWeight: '700', color: colors.ink, marginTop: 16 },
  sub: { fontSize: 15, color: colors.sub, marginTop: 6 },
  stage: { marginTop: 20, backgroundColor: colors.stage, borderRadius: size.radius, padding: 22, gap: 8 },
  big: { color: colors.paper, fontSize: 26, fontWeight: '700' },
  stageSub: { color: '#CFCABD', fontSize: 15, lineHeight: 22 },
  step: { flexDirection: 'row', alignItems: 'center', gap: 12, minHeight: size.touch, paddingHorizontal: 14, borderRadius: 12, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
  dot: { width: 14, height: 14, borderRadius: 7, backgroundColor: colors.line },
  stepText: { flex: 1, fontSize: size.body, color: colors.ink },
  stepState: { fontSize: 14, color: colors.sub },
  warn: { marginTop: 12, color: colors.signal, fontSize: 15, fontWeight: '600' },
  note: { marginTop: 12, fontSize: 14, color: colors.sub, textAlign: 'center' },
});
