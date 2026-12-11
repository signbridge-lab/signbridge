// 앱이 서버에서 받는 데이터 형태(제안). 서버 API가 정해지면 맞춰 고친다.
// 서버 API 제안: app/API.md

export type CoverMotif = 'houses' | 'sun-moon' | 'bird' | 'forest' | 'hare' | 'star';

export interface Book {
  id: string;
  title: string; // 영어 제목
  titleKo: string;
  category: 'classic' | 'folk' | 'mine'; // 세계 명작 · 전래동화 · 나만의 책
  pageCount: number;
  cover: { bg: string; fg: string; motif: CoverMotif };
}

export interface Page {
  pageNo: number;
  text: string; // 페이지 원문(영어)
  gloss: string[]; // ASL 글로스
  videoUrl: string | null; // 서버가 미리 렌더링한 수어 영상(MP4). 아직 없으면 null
}

export interface SongLine {
  t: number; // 시작 시각(초)
  text: string;
  gloss: string[];
  videoUrl: string | null;
}

export interface Song {
  id: string;
  title: string;
  titleKo: string;
  duration: number; // 초
  color: string;
  lines: SongLine[];
}

// 서버에서 변환하는 일(나만의 책 찍기, 동요 링크, 파일 올리기). 지연 스트리밍 진행 화면에 쓴다.
export type JobKind = 'book' | 'song' | 'subtitle' | 'audio';

export interface JobStep {
  key: string;
  label: string;
}

export interface Job {
  id: string;
  kind: JobKind;
  title: string; // 사용자에게 보여 줄 이름(책 이름, 링크, 파일 이름)
  steps: JobStep[];
  current: number; // 지금 하고 있는 단계 번호. steps.length면 끝
  readyIn: number | null; // 첫 영상이 준비될 때까지 남은 초. 이미 준비됐으면 0
  delay: number; // 입력 뒤 첫 영상까지 걸린(걸릴) 초. 지연 스트리밍 표시용
  resultHref: string | null; // 다 되면 열 화면(책 읽기·동요 재생)
  failed?: string; // 실패 이유
}
