import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Header, Section, SettingsButton } from '../../components/ui';
import { colors, size } from '../../theme';

// 시안 B1: 나만의 책. 카메라 스캔·변환 진행은 최종 단계(1/30~2/5)에서 서버와 연결한다.
export default function MyBooks() {
  return (
    <SafeAreaView style={styles.safe} edges={['top']}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Header title="나만의 책" right={<SettingsButton />} />
        <View style={styles.hero}>
          <Text style={styles.heroTitle}>서가에 없는 책이 있나요?</Text>
          <Text style={styles.heroText}>
            라즈베리파이 카메라에 책을 한 쪽씩 펼쳐 보여 주면 글자를 읽어 수어 그림책으로 만들어 드려요.
          </Text>
          <Text style={styles.status}>● 최종 단계에서 연결 예정</Text>
        </View>
        <Section title="내가 만든 책" note="0권" />
        <Text style={styles.empty}>아직 만든 책이 없어요.</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.paper },
  wrap: { padding: 20, maxWidth: 720, width: '100%', alignSelf: 'center' },
  hero: { backgroundColor: colors.stage, borderRadius: size.radius, padding: 20, gap: 10 },
  heroTitle: { color: colors.paper, fontSize: 19, fontWeight: '700' },
  heroText: { color: '#CFCABD', fontSize: 15, lineHeight: 22 },
  status: { color: '#9BC7A8', fontSize: 14, fontWeight: '600' },
  empty: { color: colors.sub, fontSize: 15 },
});
