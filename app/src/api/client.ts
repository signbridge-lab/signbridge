import { books, mockPages, songs } from '../data/mock';
import type { Book, Page, Song } from '../data/types';

// 서버 연결 지점. EXPO_PUBLIC_API_URL 이 없으면 가짜 데이터를 쓴다.
// 서버 API 제안(신경호와 합의 필요): app/API.md
const API_URL = process.env.EXPO_PUBLIC_API_URL?.replace(/\/$/, '');

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`${path} 응답 ${res.status}`);
  return (await res.json()) as T;
}

const wait = <T,>(value: T) => new Promise<T>((r) => setTimeout(() => r(value), 150));

export const api = {
  usingMock: !API_URL,

  listBooks(): Promise<Book[]> {
    return API_URL ? get('/books') : wait(books);
  },
  getBook(id: string): Promise<Book | undefined> {
    return API_URL ? get(`/books/${id}`) : wait(books.find((b) => b.id === id));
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
};
