// Bridge to the Python API (app.py). Outside pywebview (npm run dev) it serves sample data.
import { sample, kits } from './mock.js'

let fakeKits = structuredClone(kits)

export const preview = $state({ on: false })

const ready = new Promise((resolve) => {
  if (window.pywebview?.api) return resolve()
  window.addEventListener('pywebviewready', () => resolve(), { once: true })
  setTimeout(resolve, 1500) // not inside pywebview: fall back to sample data
})

const fake = {
  info: () => sample.info,
  list_projects: () => sample.projects,
  project: () => structuredClone(sample.project),
  choose_video: () => '/home/me/Videos/podcast.mp4',
  create_project: () => 'demo',
  presets: () => [{ name: 'Educational', text: 'Pick moments where one clear, practical insight is explained.', builtin: true },
                  { name: 'Funny', text: 'Pick the funniest moments. The punchline must be inside the clip.', builtin: true }],
  claude_models: () => ['sonnet', 'opus', 'haiku'],
  kits_list: () => ({ kits: fakeKits, files_url: '' }),
  kit_save: (k) => { const kit = { ...fakeKits[0], ...k, id: k.id ?? 'kit-' + Date.now() }; fakeKits = [...fakeKits.filter((x) => x.id !== kit.id), kit]; return kit },
  kit_delete: (id) => { fakeKits = fakeKits.filter((x) => x.id !== id) },
  kit_choose_file: (id, slot) => ({ ...fakeKits.find((k) => k.id === id), [slot]: slot + '.file' }),
  kit_clear_file: (id, slot) => ({ ...fakeKits.find((k) => k.id === id), [slot]: null }),
  clip_plan: (pid, c) => ({ options: { cold_open: false, zoom: true }, pieces: [[c.start, c.end, 'main']], duration: c.end - c.start, original: c.end - c.start }),
  checks: () => [{ id: 'ffmpeg', level: 'ok', title: 'ffmpeg found', text: '' },
                 { id: 'claude', level: 'ok', title: 'Claude Code found and logged in', text: '' },
                 { id: 'whisper', level: 'info', title: 'Whisper large-v3-turbo not downloaded yet', text: 'It downloads on the first job.' },
                 { id: 'ytdlp', level: 'warn', title: 'yt-dlp is 80 days old (2026.09.27)', text: 'YouTube links may fail to download. Update it in Settings.' },
                 { id: 'disk', level: 'ok', title: '69 GB free', text: '' }],
  update_ytdlp: () => ({ version: '2026.12.12', updated: true }),
  whisper_models: () => ({ models: { tiny: true, small: true, 'large-v3-turbo': false, 'large-v3': false }, download: {} }),
  download_model: () => null,
  claude_terminal: () => null,
  sfx_library: () => ({ folder: '~/LocalClipper/sfx', url: '', files: { 'vine boom': 'vine boom.mp3', bruh: 'bruh.mp3', 'crowd laugh': 'crowd laugh.mp3' } }),
}

export async function api(name, ...args) {
  await ready
  if (window.pywebview?.api) return window.pywebview.api[name](...args)
  preview.on = true
  return fake[name]?.(...args) ?? null
}

// Live job progress pushed from Python via window.__progress(u)
export const job = $state({ pid: null, pct: 0, label: '', step: null, step_pct: null, eta: null, error: null, done: false, cancelled: false })

window.__progress = (u) => {
  if (u.pid !== job.pid) Object.assign(job, { pid: u.pid, pct: 0, error: null, done: false, cancelled: false })
  Object.assign(job, u)
}

export function resetJob(pid) {
  Object.assign(job, { pid, pct: 0, label: 'Starting…', step: null, step_pct: null, eta: null, error: null, done: false, cancelled: false })
}

export const fmtTime = (s) => {
  if (s == null) return ''
  s = Math.round(s)
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
  return (h ? `${h}:${String(m).padStart(2, '0')}` : `${m}`) + `:${String(sec).padStart(2, '0')}`
}
