import { router } from 'expo-router';
import { useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../api/client';
import { BookCover } from '../../components/BookCover';
import { Button, Header, LinkRow, Section, SettingsButton } from '../../components/ui';
import { useAsync } from '../../lib/useAsync';
import { colors, size } from '../../theme';

// 시안 B1: 나만의 책. 서가에 없는 책은 도서관 수어 독서대(Pi 카메라)로 한 쪽씩 찍어 만든다.
// 서버 연결 전에는 "만들기"를 누르면 가짜 변환 진행 화면을 보여 준다.
export default function MyBooks() {
  const { data: mine } = useAsync(() => api.listMyBooks(), []);
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const start = async () => {
    setBusy(true);
    setError('');
    try {
      const { id } = await api.startJob('book', title.trim() || '새 책');
      router.push(`/make/${id}`);
    } catch {
      setError('시작하지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Header title="나만의 책" right={<SettingsButton />} />
        <View style={styles.hero}>
          <Text style={styles.heroTitle}>서가에 없는 책이 있나요?</Text>
          <Text style={styles.heroText}>
            도서관 수어 독서대 카메라에 책을 한 쪽씩 펼쳐 보여 주면, 글자를 읽어 수어 그림책으로 만들어 드려요. 처음 한 번은 조금
            기다려야 하고, 다음부터는 바로 볼 수 있어요.
          </Text>
          <TextInput
            value={title}
            onChangeText={setTitle}
            placeholder="책 이름 (예: 우리 집 고양이)"
            placeholderTextColor="#8E897C"
            style={styles.input}
            accessibilityLabel="만들 책 이름"
          />
          <Button label={busy ? '시작하는 중…' : '책 찍어서 만들기'} onPress={start} disabled={busy} style={{ backgroundColor: colors.signal }} />
          {error ? <Text style={styles.err} accessibilityLiveRegion="polite">{error}</Text> : null}
        </View>

        <Section title="내가 만든 책" note={`${mine?.length ?? 0}권`} />
        {(mine ?? []).map((b) => (
          <LinkRow key={b.id} href={`/book/${b.id}`} label={`${b.titleKo} 읽기`}>
            <View style={{ width: 64 }}>
              <BookCover book={b} height={88} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={styles.title}>{b.titleKo}</Text>
              <Text style={styles.sub}>
                {b.title} · {b.pageCount}쪽
              </Text>
            </View>
          </LinkRow>
        ))}
        {mine && mine.length === 0 ? <Text style={styles.sub}>아직 만든 책이 없어요.</Text> : null}
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, paddingBottom: 40, maxWidth: 720, width: '100%', alignSelf: 'center' },
  hero: { backgroundColor: colors.stage, borderRadius: size.radius, padding: 20, gap: 12 },
  heroTitle: { color: colors.paper, fontSize: 19, fontWeight: '700' },
  heroText: { color: '#CFCABD', fontSize: 15, lineHeight: 22 },
  input: {
    minHeight: size.button,
    borderRadius: 14,
    backgroundColor: '#2A2925',
    paddingHorizontal: 16,
    fontSize: size.body,
    color: colors.paper,
  },
  err: { color: '#F2A48F', fontSize: 15, fontWeight: '600' },
  title: { fontSize: 17, fontWeight: '700', color: colors.ink },
  sub: { fontSize: 13, color: colors.sub, marginTop: 2 },
});
