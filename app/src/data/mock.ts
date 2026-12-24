import { coverColors } from '../theme';
import type { Book, Page, Song } from './types';

// 1차 프로토타입·중간 발표(2027-01-22)용 가짜 데이터.
// 글은 공공 저작물 이야기(이솝·전래동화)를 팀이 쉬운 문장으로 새로 쓴 것이다.
// 영상은 아직 그 문장의 수어가 아니다. 새 아동 아바타로 렌더링한 낱말 샘플 5개
// (감사·커피·우유·춥다·자다, public/mock-media/)를 돌려 쓴다.
export const mockVideos = [
  'mock-media/sign-thanks.mp4',
  'mock-media/sign-coffee.mp4',
  'mock-media/sign-milk.mp4',
  'mock-media/sign-cold.mp4',
  'mock-media/sign-sleep.mp4',
];
const A = mockVideos[0];
const B = mockVideos[1];

export const books: Book[] = [
  {
    id: 'tortoise-hare',
    title: 'The Tortoise and the Hare',
    titleKo: '토끼와 거북이',
    category: 'classic',
    pageCount: 5,
    cover: { bg: coverColors.sage, fg: '#F4F1EA', motif: 'hare' },
  },
  {
    id: 'three-little-pigs',
    title: 'The Three Little Pigs',
    titleKo: '아기 돼지 삼 형제',
    category: 'classic',
    pageCount: 3,
    cover: { bg: coverColors.rose, fg: '#FBF9F4', motif: 'houses' },
  },
  {
    id: 'sun-and-moon',
    title: 'The Sun and the Moon',
    titleKo: '해님 달님',
    category: 'folk',
    pageCount: 3,
    cover: { bg: coverColors.night, fg: coverColors.mustard, motif: 'sun-moon' },
  },
  {
    id: 'ugly-duckling',
    title: 'The Ugly Duckling',
    titleKo: '미운 아기 오리',
    category: 'classic',
    pageCount: 3,
    cover: { bg: coverColors.sky, fg: '#FBF9F4', motif: 'bird' },
  },
];

const pages: Record<string, Page[]> = {
  'tortoise-hare': [
    { pageNo: 1, text: 'A hare lived in the forest. He was very fast.', gloss: ['FOREST', 'RABBIT', 'LIVE', 'FAST'], videoUrl: A },
    { pageNo: 2, text: 'A tortoise lived there too. She was very slow.', gloss: ['TURTLE', 'ALSO', 'LIVE', 'SLOW'], videoUrl: B },
    { pageNo: 3, text: 'The hare laughed at the slow tortoise.', gloss: ['RABBIT', 'LAUGH-AT', 'TURTLE', 'SLOW'], videoUrl: A },
    { pageNo: 4, text: '"Let\'s have a race," said the tortoise.', gloss: ['TURTLE', 'SAY', 'RACE', 'WE'], videoUrl: B },
    { pageNo: 5, text: 'The hare slept. The tortoise kept going and won.', gloss: ['RABBIT', 'SLEEP', 'TURTLE', 'GO-ON', 'WIN'], videoUrl: A },
  ],
  'three-little-pigs': [
    { pageNo: 1, text: 'Three little pigs left home.', gloss: ['THREE', 'PIG', 'SMALL', 'LEAVE', 'HOME'], videoUrl: B },
    { pageNo: 2, text: 'Each pig built a house.', gloss: ['EACH', 'PIG', 'BUILD', 'HOUSE'], videoUrl: A },
    { pageNo: 3, text: 'The brick house was strong.', gloss: ['BRICK', 'HOUSE', 'STRONG'], videoUrl: B },
  ],
  'sun-and-moon': [
    { pageNo: 1, text: 'A brother and a sister lived with their mother.', gloss: ['BROTHER', 'SISTER', 'MOTHER', 'LIVE'], videoUrl: A },
    { pageNo: 2, text: 'A tiger came to the door.', gloss: ['TIGER', 'COME', 'DOOR'], videoUrl: B },
    { pageNo: 3, text: 'They went up to the sky.', gloss: ['THEY', 'GO-UP', 'SKY'], videoUrl: A },
  ],
  'ugly-duckling': [
    { pageNo: 1, text: 'One duckling looked different.', gloss: ['ONE', 'DUCK', 'SMALL', 'LOOK', 'DIFFERENT'], videoUrl: B },
    { pageNo: 2, text: 'He was sad and alone.', gloss: ['HE', 'SAD', 'ALONE'], videoUrl: A },
    { pageNo: 3, text: 'In spring, he was a beautiful swan.', gloss: ['SPRING', 'HE', 'BEAUTIFUL', 'SWAN'], videoUrl: B },
  ],
};

export const songs: Song[] = [
  {
    id: 'twinkle',
    title: 'Twinkle, Twinkle, Little Star',
    titleKo: '반짝반짝 작은 별',
    duration: 134,
    color: coverColors.night,
    lines: [
      { t: 7, text: 'Twinkle, twinkle, little star', gloss: ['STAR', 'TWINKLE', 'SMALL'], videoUrl: A },
      { t: 12, text: 'How I wonder what you are', gloss: ['WONDER', 'YOU', 'WHAT'], videoUrl: B },
      { t: 17, text: 'Up above the world so high', gloss: ['WORLD', 'ABOVE', 'HIGH'], videoUrl: A },
      { t: 22, text: 'Like a diamond in the sky', gloss: ['SKY', 'fs-DIAMOND'], videoUrl: B },
    ],
  },
  {
    id: 'row-boat',
    title: 'Row, Row, Row Your Boat',
    titleKo: '노 젓기 노래',
    duration: 108,
    color: coverColors.sky,
    lines: [
      { t: 3, text: 'Row, row, row your boat', gloss: ['ROW', 'YOUR', 'BOAT'], videoUrl: A },
      { t: 8, text: 'Gently down the stream', gloss: ['GENTLE', 'DOWN', 'RIVER'], videoUrl: B },
    ],
  },
];

// 쪽마다 다른 샘플 영상이 나오게 5개를 차례로 배정한다.
let n = 0;
for (const list of Object.values(pages)) for (const p of list) p.videoUrl = mockVideos[n++ % mockVideos.length];
for (const s of songs) s.lines.forEach((l, i) => (l.videoUrl = mockVideos[(i + 2) % mockVideos.length]));

// 나만의 책(시안 B1): Pi 카메라로 찍어 만든 책. 지금은 예시 1권.
export const myBooks: Book[] = [
  {
    id: 'mine-my-cat',
    title: 'My Cat Nabi',
    titleKo: '우리 집 고양이 나비',
    category: 'mine',
    pageCount: 3,
    cover: { bg: coverColors.mustard, fg: '#17160F', motif: 'star' },
  },
];
pages['mine-my-cat'] = [
  { pageNo: 1, text: 'I have a cat. Her name is Nabi.', gloss: ['I', 'HAVE', 'CAT', 'NAME', 'fs-NABI'], videoUrl: mockVideos[2] },
  { pageNo: 2, text: 'Nabi likes milk.', gloss: ['fs-NABI', 'LIKE', 'MILK'], videoUrl: mockVideos[2] },
  { pageNo: 3, text: 'At night, Nabi sleeps with me.', gloss: ['NIGHT', 'fs-NABI', 'SLEEP', 'WITH', 'ME'], videoUrl: mockVideos[4] },
];

export const mockPages = pages;
