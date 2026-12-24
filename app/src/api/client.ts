import { books, mockPages, myBooks, songs } from '../data/mock';
import type { Book, Job, JobKind, JobStep, Page, Song } from '../data/types';

// 서버 연결 지점. EXPO_PUBLIC_API_URL 이 없으면 가짜 데이터를 쓴다.
// 서버 API 제안(신경호와 합의 필요): app/API.md
const API_URL = process.env.EXPO_PUBLIC_API_URL?.replace(/\/$/, '');

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`${path} 응답 ${res.status}`);
  return (await res.json()) as T;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`${path} 응답 ${res.status}`);
  return (await res.json()) as T;
}

const wait = <T,>(value: T) => new Promise<T>((r) => setTimeout(() => r(value), 150));

// ---- 가짜 변환 작업: 단계마다 몇 초씩 걸리는 것처럼 보여 준다(지연 스트리밍 확인용).
const STEPS: Record<JobKind, JobStep[]> = {
  book: [
    { key: 'read', label: '책 글자 읽기' },
    { key: 'gloss', label: '수어 문장(글로스)으로 바꾸기' },
    { key: 'motion', label: '손·표정 동작 만들기' },
    { key: 'render', label: '수어 영상 만들기' },
  ],
  song: [
    { key: 'fetch', label: '노래 소리 받기' },
    { key: 'listen', label: '반주 빼고 가사 듣기' },
    { key: 'gloss', label: '가사를 수어 문장으로 바꾸기' },
    { key: 'render', label: '수어 영상 만들기' },
  ],
  subtitle: [
    { key: 'parse', label: '자막 파일 읽기' },
    { key: 'gloss', label: '수어 문장으로 바꾸기' },
    { key: 'render', label: '수어 영상 만들기' },
  ],
  audio: [
    { key: 'listen', label: '소리에서 말 듣기' },
    { key: 'gloss', label: '수어 문장으로 바꾸기' },
    { key: 'render', label: '수어 영상 만들기' },
  ],
};
interface ServerJob {
  status: 'processing' | 'done' | 'failed';
  kind?: JobKind;
  title?: string;
  step?: number;
  startsIn: number | null;
  delay?: number;
  ready?: { index: number; videoUrl: string }[];
  total?: number;
  bookId?: string;
  songId?: string;
  error?: string;
}
const STEP_SEC = 7; // 가짜 단계 하나에 걸리는 초
const mockJobs = new Map<string, { kind: JobKind; title: string; started: number }>();

function mockJob(id: string): Job | undefined {
  const j = mockJobs.get(id);
  if (!j) return undefined;
  const steps = STEPS[j.kind];
  const sec = (Date.now() - j.started) / 1000;
  const current = Math.min(steps.length, Math.floor(sec / STEP_SEC));
  // 마지막 단계(영상 만들기)에 들어간 지 3초면 첫 영상이 준비된다.
  const delay = (steps.length - 1) * STEP_SEC + 3;
  const resultHref = j.kind === 'book' ? '/book/mine-my-cat' : '/song/twinkle';
  return {
    id,
    kind: j.kind,
    title: j.title,
    steps,
    current,
    readyIn: Math.max(0, Math.ceil(delay - sec)),
    delay,
    resultHref: sec >= delay ? resultHref : null,
  };
}

export const api = {
  usingMock: !API_URL,
  // 파일 업로드(multipart)는 서버와 아직 연결 안 됨
  fileUploadReady: !API_URL,

  listBooks(): Promise<Book[]> {
    return API_URL ? get('/books') : wait(books);
  },
  listMyBooks(): Promise<Book[]> {
    return API_URL ? get('/my-books') : wait(myBooks);
  },
  getBook(id: string): Promise<Book | undefined> {
    return API_URL ? get(`/books/${id}`) : wait([...books, ...myBooks].find((b) => b.id === id));
  },
  getPages(bookId: string): Promise<Page[]> {
    return API_URL ? get(`/books/${bookId}/pages`) : wait(mockPages[bookId] ?? []);
  },
  listSongs(): Promise<Song[]> {
    return API_URL ? get('/songs') : wait(songs);
  },
  getSong(id: string): Promise<Song | undefined> {
    return API_URL ? get(`/songs/${id}`) : wait(songs.find((s) => s.id === id));
  },

  // 변환 시작: 동요 링크, 자막·오디오 파일, 나만의 책. 서버는 작업 id를 돌려준다.
  // 파일(자막·오디오)은 아직 서버로 보내지 않는다. 서버 모드에서는 upload 화면이 보내기를 막는다(multipart 연결 후 풀기).
  // 서버: API.md의 POST /songs · /subtitles · /audio, 응답 { jobId }.
  startJob(kind: JobKind, title: string, input?: { url?: string }): Promise<{ id: string }> {
    if (API_URL) {
      const path = { song: '/songs', subtitle: '/subtitles', audio: '/audio', book: '/my-books' }[kind];
      return post<{ jobId: string }>(path, { title, ...input }).then((r) => ({ id: r.jobId }));
    }
    const id = `job-${Date.now().toString(36)}`;
    mockJobs.set(id, { kind, title, started: Date.now() });
    return wait({ id });
  },
  // 서버: API.md의 GET /jobs/{jobId} 응답을 화면용 Job으로 바꾼다(단계 이름은 서버 합의 후 맞춤).
  getJob(id: string): Promise<Job | undefined> {
    if (!API_URL) return wait(mockJob(id));
    return get<ServerJob>(`/jobs/${id}`).then((r) => ({
      id,
      kind: r.kind ?? 'song',
      title: r.title ?? '',
      steps: STEPS[r.kind ?? 'song'],
      current: r.status === 'done' ? STEPS[r.kind ?? 'song'].length : (r.step ?? 0),
      readyIn: r.ready?.length ? 0 : r.startsIn,
      delay: r.delay ?? r.startsIn ?? 0,
      // 재생할 곳(bookId·songId)이 있을 때만 "지금 보기"를 켠다.
      resultHref: !r.ready?.length ? null : r.kind === 'book' ? (r.bookId ? `/book/${r.bookId}` : null) : r.songId ? `/song/${r.songId}` : null,
      failed: r.status === 'failed' ? (r.error ?? '변환에 실패했어요') : undefined,
    }));
  },
};
