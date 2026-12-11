import * as DocumentPicker from 'expo-document-picker';
import { router } from 'expo-router';
import { useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../api/client';
import { Button } from '../components/ui';
import type { JobKind } from '../data/types';
import { colors, size } from '../theme';

const SUB = ['srt', 'vtt'];
const AUDIO = ['mp3', 'wav', 'm4a', 'aac', 'ogg', 'flac'];
const MAX_MB = 50;

// 파일 올리기: 자막(SRT·VTT) 또는 오디오 파일. 동요 링크가 안 열릴 때의 대안이기도 하다.
export default function Upload() {
  const [file, setFile] = useState<DocumentPicker.DocumentPickerAsset | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const ext = file?.name.split('.').pop()?.toLowerCase() ?? '';
  const kind: JobKind | null = SUB.includes(ext) ? 'subtitle' : AUDIO.includes(ext) ? 'audio' : null;

  const pick = async () => {
    setError('');
    const res = await DocumentPicker.getDocumentAsync({ copyToCacheDirectory: true, multiple: false });
    if (res.canceled) return;
    const f = res.assets[0];
    const e = f.name.split('.').pop()?.toLowerCase() ?? '';
    if (![...SUB, ...AUDIO].includes(e)) {
      setFile(null);
      setError('자막(SRT·VTT)이나 오디오(MP3·WAV·M4A) 파일만 올릴 수 있어요.');
      return;
    }
    if (f.size && f.size > MAX_MB * 1024 * 1024) {
      setFile(null);
      setError(`파일이 너무 커요. ${MAX_MB}MB 이하로 올려 주세요.`);
      return;
    }
    setFile(f);
  };

  const send = async () => {
    if (!file || !kind || !api.fileUploadReady) return;
    setBusy(true);
    try {
      const { id } = await api.startJob(kind, file.name);
      router.replace(`/make/${id}`);
    } catch {
      setError('보내지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요.');
    } finally {
      setBusy(false);
    }
  };

  const goBack = () => (router.canGoBack() ? router.back() : router.replace('/songs'));

  return (
    <SafeAreaView style={styles.safe}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Button label="← 뒤로" kind="secondary" onPress={goBack} style={{ alignSelf: 'flex-start', minHeight: size.touch }} />
        <Text style={styles.h1} accessibilityRole="header">
          파일 올리기
        </Text>
        <Text style={styles.sub}>자막 파일은 글을 그대로, 오디오 파일은 소리에서 말을 들어 수어로 바꿔요.</Text>

        <View style={styles.box}>
          <Text style={styles.boxTitle}>{file ? file.name : '아직 고른 파일이 없어요'}</Text>
          <Text style={styles.boxSub}>
            {file ? `${kind === 'subtitle' ? '자막' : '오디오'} · ${file.size ? (file.size / 1024 / 1024).toFixed(1) + 'MB' : '크기 모름'}` : 'SRT · VTT · MP3 · WAV · M4A, 50MB 이하'}
          </Text>
          <Button label={file ? '다른 파일 고르기' : '파일 고르기'} kind="secondary" onPress={pick} />
        </View>
        {error ? (
          <Text style={styles.error} accessibilityLiveRegion="polite">
            {error}
          </Text>
        ) : null}

        <Button
          label={busy ? '보내는 중…' : '수어로 바꾸기'}
          onPress={send}
          disabled={!file || !kind || busy || !api.fileUploadReady}
          style={{ marginTop: 20 }}
        />
        {!api.fileUploadReady ? <Text style={styles.error}>서버로 파일을 보내는 기능은 아직 연결 전이에요.</Text> : null}
        <Text style={styles.note}>저작권이 있는 노래·영상은 올리지 말아 주세요. 올린 소리는 변환한 뒤 바로 지워요.</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, paddingBottom: 40, maxWidth: 720, width: '100%', alignSelf: 'center' },
  h1: { fontSize: 28, fontWeight: '700', color: colors.ink, marginTop: 16 },
  sub: { fontSize: 15, color: colors.sub, marginTop: 6, lineHeight: 22 },
  box: { marginTop: 20, padding: 18, borderRadius: size.radius, borderWidth: 2, borderStyle: 'dashed', borderColor: colors.line, backgroundColor: colors.card, gap: 10 },
  boxTitle: { fontSize: size.body, fontWeight: '700', color: colors.ink },
  boxSub: { fontSize: 14, color: colors.sub },
  error: { marginTop: 12, color: colors.signal, fontSize: 15, fontWeight: '600' },
  note: { marginTop: 14, fontSize: 13, color: colors.sub, lineHeight: 19 },
});
