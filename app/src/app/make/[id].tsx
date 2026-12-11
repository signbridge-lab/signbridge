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

  useEffect(() => {
    let alive = true;
    const tick = () =>
      api
        .getJob(id)
        .then((j) => {
          if (!alive) return;
          if (!j) setMissing(true);
          setJob(j);
        })
        .catch(() => alive && setMissing(true));
    tick();
    const t = setInterval(tick, 1000);
    return () => {
      alive = false;
      clearInterval(t);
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
  return (
    <SafeAreaView style={styles.safe}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Button label="← 뒤로" kind="secondary" onPress={goBack} style={{ alignSelf: 'flex-start', minHeight: size.touch }} />
        <Text style={styles.h1} accessibilityRole="header">
          {job ? KIND_TITLE[job.kind] : '불러오는 중'}
        </Text>
        {job ? <Text style={styles.sub} numberOfLines={2}>{job.title}</Text> : null}

        <View style={styles.stage} accessibilityLiveRegion="polite">
          <Text style={styles.big}>{ready ? '첫 영상 준비됨' : job ? `약 ${job.readyIn}초 뒤 시작` : '…'}</Text>
          <Text style={styles.stageSub}>
            방송 수어 통역처럼 조금 늦게 시작하지만, 시작하면 멈추지 않고 이어서 나와요.
            {job ? ` (입력 뒤 ${job.delay}초 늦게)` : ''}
          </Text>
        </View>

        <View style={{ marginTop: 20, gap: 10 }}>
          {(job?.steps ?? []).map((s, i) => {
            const state = i < job!.current ? 'done' : i === job!.current ? 'now' : 'wait';
            return (
              <View key={s.key} style={styles.step} accessibilityLabel={`${s.label} ${state === 'done' ? '끝남' : state === 'now' ? '하는 중' : '기다림'}`}>
                <View style={[styles.dot, state === 'done' && { backgroundColor: colors.done }, state === 'now' && { backgroundColor: colors.signal }]} />
                <Text style={[styles.stepText, state === 'wait' && { color: colors.sub }, state === 'now' && { fontWeight: '700' }]}>{s.label}</Text>
                <Text style={styles.stepState}>{state === 'done' ? '끝' : state === 'now' ? '하는 중' : ''}</Text>
              </View>
            );
          })}
        </View>

        <Button
          label={ready ? '지금 보기' : '준비되면 볼 수 있어요'}
          disabled={!ready}
          onPress={() => job?.resultHref && router.replace(job.resultHref as never)}
          style={{ marginTop: 28 }}
        />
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
  note: { marginTop: 12, fontSize: 14, color: colors.sub, textAlign: 'center' },
});
