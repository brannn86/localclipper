// Sample data for browser-only preview (npm run dev). Same shapes as the Python API in app.py.

export const kits = [
  { id: 'k1', name: 'OZ Media', color: '#ff6b3d', font: 'Montserrat ExtraBold', intro: 'oz_intro.mp4', outro: 'oz_outro.mp4', logo: 'oz_logo.png', assets: 4 },
  { id: 'k2', name: 'Podcast Kopi', color: '#c8a26b', font: 'Poppins Bold', intro: 'kopi_intro.mp4', outro: null, logo: 'kopi_logo.png', assets: 2 },
  { id: 'k3', name: 'Minimal', color: '#ffffff', font: 'Inter Bold', intro: null, outro: null, logo: null, assets: 0 },
]

export const models = [
  { id: 'small', label: 'small', size: '0.5 GB', note: 'Fast draft' },
  { id: 'large-v3-turbo', label: 'large-v3-turbo', size: '1.6 GB', note: 'Recommended' },
  { id: 'large-v3', label: 'large-v3', size: '3.1 GB', note: 'Best accuracy (Sundanese)' },
]

export const languages = [
  { id: null, label: 'Auto detect' },
  { id: 'id', label: 'Indonesian' },
  { id: 'su', label: 'Sundanese' },
  { id: 'en', label: 'English' },
]

export const safeZones = {
  TikTok: { top: 10, bottom: 20, left: 5, right: 12 },
  Reels: { top: 12, bottom: 20, left: 5, right: 10 },
  Shorts: { top: 10, bottom: 18, left: 5, right: 12 },
}

const text = 'Masalahnya bukan di rasa kopi kita itu enak banget tapi branding nya yang masih kalah sama brand luar makanya kita harus belajar cerita'
const words = text.split(' ').map((w, i) => ({ w, start: 252 + i * 0.42, end: 252 + i * 0.42 + 0.38, p: 0.9 }))

const clip = (id, start, end, score, title, hook, hashtags) => ({
  id, start, end, score, title, hook, hashtags, selected: true, reason: '',
  caption: 'Kopi kita enak, tapi kenapa susah bersaing? 👀',
  framing: [
    { start: 0, end: 8, mode: 'face', x: 0.3, faces: [0.3, 0.7] },
    { start: 8, end: 14, mode: 'split', x: 0.3, x2: 0.7, faces: [0.3, 0.7] },
    { start: 14, end: end - start, mode: 'face', x: 0.7, faces: [0.3, 0.7] },
  ],
})

export const sample = {
  info: { platform: 'Browser preview', whisper: 'faster-whisper', device: 'cpu', compute_type: 'int8', encoder: 'libx264',
          claude: true, ffmpeg: true, media: '', projects_dir: '~/LocalClipper/projects', running: null },
  projects: [
    { id: 'demo', title: 'Podcast Eps 42 — Bisnis Kopi Lokal', source: 'https://youtube.com/watch?v=abc123', duration: 4360, clips: 3, rendered: 0, status: 'Ready', settings: {} },
  ],
  project: {
    id: 'demo', media: '', source_file: null, outputs: [],
    project: { title: 'Podcast Eps 42 — Bisnis Kopi Lokal', source: 'https://youtube.com/watch?v=abc123', duration: 4360,
               settings: { formats: ['9x16'], safe: 'TikTok', model: 'large-v3-turbo' } },
    clips: [
      clip(1, 252, 303, 94, 'Kenapa kopi lokal kalah branding?', 'Masalahnya bukan di rasa…', ['#kopilokal', '#bisnis']),
      clip(2, 760, 818, 91, 'Modal 5 juta buka coffee shop?', 'Bisa, tapi ada syaratnya', ['#coffeeshop']),
      clip(3, 1265, 1304, 88, 'Kesalahan terbesar pemilik kedai', 'Semua orang bikin kesalahan ini', ['#tipsbisnis']),
    ],
    transcript: { lang: 'id', duration: 4360, segments: [{ start: 252, end: 270, text, words }] },
  },
}
