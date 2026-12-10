import { useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { Button, Header, LinkRow, Section, SettingsButton } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import { colors, size } from '../../theme';

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

// 시안 C1: 유튜브 링크 넣기 + 최근 본 동요
export default function Songs() {
  const { data: songs } = useAsync(() => api.listSongs(), []);
  const [link, setLink] = useState('');
  const [notice, setNotice] = useState('');

  const submit = () => {
    // 1/16 이후 POST /songs 로 연결. 지금은 안내만 한다.
    setNotice(api.usingMock ? '서버 연결 전이라 아래 예시 동요로 확인해 주세요.' : '보냈어요. 가사를 듣는 중이에요.');
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Header title="동요" right={<SettingsButton />} />
        <TextInput
          value={link}
          onChangeText={setLink}
          placeholder="유튜브 동요 링크 붙여넣기"
          placeholderTextColor={colors.sub}
          style={styles.input}
          autoCapitalize="none"
          keyboardType="url"
          accessibilityLabel="유튜브 동요 링크"
        />
        <Button label="수어로 바꾸기" onPress={submit} disabled={!link.trim()} style={{ marginTop: 10 }} />
        <Text style={styles.help}>
          {notice || '유튜브 앱에서 공유 → SignBridge를 누르거나 링크를 붙여 넣어요. 영상 자막이 아니라 노래 소리에서 가사를 들어요.'}
        </Text>

        <Section title="최근 본 동요" note={`${songs?.length ?? 0}곡`} />
        {(songs ?? []).map((s) => (
          <LinkRow key={s.id} href={`/song/${s.id}`} label={`${s.titleKo} 재생`}>
            <View style={[styles.thumb, { backgroundColor: s.color }]}>
              <Text style={{ color: '#fff', fontSize: 16 }}>▶</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.title}>{s.titleKo}</Text>
              <Text style={styles.sub}>
                {s.title} · {fmt(s.duration)}
              </Text>
            </View>
          </LinkRow>
        ))}
        <Text style={[styles.sub, { marginTop: 16 }]}>링크가 안 열리면 오디오·자막 파일 올리기 (준비 중)</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, paddingBottom: 40, maxWidth: 720, width: '100%', alignSelf: 'center' },
  input: {
    minHeight: size.button,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    paddingHorizontal: 16,
    fontSize: size.body,
    color: colors.ink,
  },
  help: { marginTop: 12, padding: 14, borderRadius: 12, backgroundColor: colors.chip, fontSize: 14, lineHeight: 21, color: colors.sub },
  thumb: { width: 72, height: 48, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  title: { fontSize: 17, fontWeight: '700', color: colors.ink },
  sub: { fontSize: 13, color: colors.sub, marginTop: 2 },
});
