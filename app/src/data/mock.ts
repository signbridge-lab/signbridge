import { coverColors } from '../theme';
import type { Book, Page, Song } from './types';

// 1차 프로토타입·중간 발표(2027-01-22)용 가짜 데이터.
// 1차 콘텐츠는 동화 '피노키오'(18쪽)와 동요 '반짝반짝 작은 별'이다(2026-12-28 확정). 나머지 책·동요는 서가 모양을 보는 예시다.
// 두 콘텐츠의 글은 llm/vocab/texts/, 글로스는 llm/vocab/coverage.csv의 임시 추정이다. LLM 워커의 글로스가 나오면 바꾼다.
// 글은 공공 저작물 이야기를 팀이 쉬운 문장으로 새로 쓴 것이다.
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
    id: 'pinocchio',
    title: 'Pinocchio',
    titleKo: '피노키오',
    category: 'classic',
    pageCount: 18,
    cover: { bg: coverColors.sage, fg: '#F4F1EA', motif: 'forest' },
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
  pinocchio: [
    { pageNo: 1, text: 'Geppetto is an old man. He is poor and sad. He wants a son.', gloss: ['fs-GEPPETTO', 'OLD', 'MAN', 'HE', 'POOR', 'SAD', 'HE', 'WANT', 'SON'], videoUrl: null },
    { pageNo: 2, text: 'One day, Geppetto finds wood. He makes a boy from the wood. He names the boy Pinocchio.', gloss: ['ONE', 'DAY', 'fs-GEPPETTO', 'FIND', 'WOOD', 'HE', 'MAKE', 'BOY', 'FROM', 'WOOD', 'HE', 'NAME', 'BOY', 'fs-PINOCCHIO'], videoUrl: null },
    { pageNo: 3, text: 'Pinocchio can walk and talk! Geppetto is very happy. "You are my son," he says.', gloss: ['fs-PINOCCHIO', 'CAN', 'WALK', 'TALK', 'fs-GEPPETTO', 'VERY', 'HAPPY', 'YOU', 'MY', 'SON', 'HE', 'SAY'], videoUrl: null },
    { pageNo: 4, text: 'Geppetto has no money. But he buys Pinocchio a book. "Go to school," he says.', gloss: ['fs-GEPPETTO', 'NOT', 'HAVE', 'MONEY', 'BUT', 'HE', 'BUY', 'fs-PINOCCHIO', 'BOOK', 'GO', 'SCHOOL', 'HE', 'SAY'], videoUrl: null },
    { pageNo: 5, text: 'But Pinocchio does not go to school. He sells the book. He wants to play.', gloss: ['BUT', 'fs-PINOCCHIO', 'NOT', 'GO', 'SCHOOL', 'HE', 'SELL', 'BOOK', 'HE', 'WANT', 'PLAY'], videoUrl: null },
    { pageNo: 6, text: 'A cricket talks to Pinocchio. "Be good. Go home to your father." Pinocchio is angry. He does not listen.', gloss: ['BUG', 'TALK', 'fs-PINOCCHIO', 'GOOD', 'GO', 'HOME', 'YOUR', 'FATHER', 'fs-PINOCCHIO', 'ANGRY', 'HE', 'NOT', 'LISTEN'], videoUrl: null },
    { pageNo: 7, text: 'A man gives Pinocchio money. Pinocchio wants to go home to his father.', gloss: ['MAN', 'GIVE', 'fs-PINOCCHIO', 'MONEY', 'fs-PINOCCHIO', 'WANT', 'GO', 'HOME', 'HIS', 'FATHER'], videoUrl: null },
    { pageNo: 8, text: 'Then he meets a fox and a cat. They are bad. They take his money and run.', gloss: ['THEN', 'HE', 'MEET', 'FOX', 'CAT', 'THEY', 'BAD', 'THEY', 'TAKE', 'HIS', 'MONEY', 'RUN'], videoUrl: null },
    { pageNo: 9, text: 'Pinocchio is scared and sad. A fairy finds him and helps him.', gloss: ['fs-PINOCCHIO', 'SCARED', 'SAD', 'WOMAN', 'FIND', 'HE', 'HELP', 'HE'], videoUrl: null },
    { pageNo: 10, text: '"Where is your money?" says the fairy. Pinocchio tells a lie. His nose grows long! He lies again, and his nose grows and grows.', gloss: ['WHERE', 'YOUR', 'MONEY', 'SAY', 'WOMAN', 'fs-PINOCCHIO', 'LIE', 'LIE', 'HIS', 'NOSE', 'GROW', 'LONG', 'HE', 'LIE', 'AGAIN', 'HIS', 'NOSE', 'GROW', 'GROW'], videoUrl: null },
    { pageNo: 11, text: 'Pinocchio cries. "I am sorry," he says. The fairy smiles, and his nose is small again.', gloss: ['fs-PINOCCHIO', 'CRY', 'I', 'SORRY', 'HE', 'SAY', 'WOMAN', 'SMILE', 'HIS', 'NOSE', 'SMALL', 'AGAIN'], videoUrl: null },
    { pageNo: 12, text: 'Then a friend comes. "Come to Toy Land! No school! Play every day!" Pinocchio goes.', gloss: ['THEN', 'FRIEND', 'COME', 'COME', 'TOY', 'PLACE', 'NOT', 'SCHOOL', 'PLAY', 'EVERYDAY', 'fs-PINOCCHIO', 'GO'], videoUrl: null },
    { pageNo: 13, text: 'They play and play. But one morning, they have donkey ears! Pinocchio is surprised and scared. They are donkeys!', gloss: ['THEY', 'PLAY', 'PLAY', 'BUT', 'ONE', 'MORNING', 'THEY', 'HAVE', 'DONKEY', 'EAR', 'fs-PINOCCHIO', 'SURPRISE', 'SCARED', 'THEY', 'DONKEY'], videoUrl: null },
    { pageNo: 14, text: 'Pinocchio jumps into the sea. He is a wooden boy again. Then a very big fish eats him!', gloss: ['fs-PINOCCHIO', 'JUMP', 'IN', 'OCEAN', 'HE', 'WOOD', 'BOY', 'AGAIN', 'THEN', 'VERY', 'BIG', 'FISH', 'EAT', 'HE'], videoUrl: null },
    { pageNo: 15, text: 'In the fish, Pinocchio finds Geppetto! Geppetto came to the sea to find his son. They hug and cry.', gloss: ['IN', 'FISH', 'fs-PINOCCHIO', 'FIND', 'fs-GEPPETTO', 'fs-GEPPETTO', 'COME', 'OCEAN', 'FIND', 'HIS', 'SON', 'THEY', 'HUG', 'CRY'], videoUrl: null },
    { pageNo: 16, text: 'At night, the fish sleeps. Pinocchio and Geppetto swim home.', gloss: ['NIGHT', 'FISH', 'SLEEP', 'fs-PINOCCHIO', 'fs-GEPPETTO', 'SWIM', 'HOME'], videoUrl: null },
    { pageNo: 17, text: 'Pinocchio works every day. He helps his father. He goes to school. He does not lie.', gloss: ['fs-PINOCCHIO', 'WORK', 'EVERYDAY', 'HE', 'HELP', 'HIS', 'FATHER', 'HE', 'GO', 'SCHOOL', 'HE', 'NOT', 'LIE'], videoUrl: null },
    { pageNo: 18, text: 'One morning, Pinocchio wakes up. He is a real boy! "I love you, my son," says Geppetto. They are very happy.', gloss: ['ONE', 'MORNING', 'fs-PINOCCHIO', 'WAKE-UP', 'HE', 'REAL', 'BOY', 'I', 'LOVE', 'YOU', 'MY', 'SON', 'SAY', 'fs-GEPPETTO', 'THEY', 'VERY', 'HAPPY'], videoUrl: null },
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
      { t: 7, text: 'Twinkle, twinkle, little star,', gloss: ['SHINE', 'SHINE', 'SMALL', 'STAR'], videoUrl: null },
      { t: 12, text: 'How I wonder what you are!', gloss: ['HOW', 'I', 'WONDER', 'WHAT', 'YOU'], videoUrl: null },
      { t: 17, text: 'Up above the world so high,', gloss: ['UP', 'UP', 'WORLD', 'HIGH'], videoUrl: null },
      { t: 22, text: 'Like a diamond in the sky.', gloss: ['SAME', 'DIAMOND', 'IN', 'SKY'], videoUrl: null },
      { t: 27, text: 'Twinkle, twinkle, little star,', gloss: ['SHINE', 'SHINE', 'SMALL', 'STAR'], videoUrl: null },
      { t: 32, text: 'How I wonder what you are!', gloss: ['HOW', 'I', 'WONDER', 'WHAT', 'YOU'], videoUrl: null },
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
