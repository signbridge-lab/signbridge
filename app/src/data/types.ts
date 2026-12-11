// 앱이 서버에서 받는 데이터 형태(제안). 서버 API가 정해지면 맞춰 고친다.
// 서버 API 제안: app/API.md

export type CoverMotif = 'houses' | 'sun-moon' | 'bird' | 'forest' | 'hare' | 'star';

export interface Book {
  id: string;
  title: string; // 영어 제목
  titleKo: string;
  category: 'classic' | 'folk'; // 세계 명작 · 전래동화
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
