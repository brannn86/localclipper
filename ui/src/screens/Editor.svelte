<script>
  import { onMount } from 'svelte'
  import { api, resetJob, fmtTime } from '../api.svelte.js'
  import { safeZones } from '../mock.js'
  let { go, ctx } = $props()

  let p = $state(null)
  let clip = $state(null)
  let saved = $state('')
  let tab = $state('Subtitles')
  let format = $state('9x16')
  let showSafe = $state(true)
  let platform = $state('TikTok')
  let playing = $state(false)
  let now = $state(0) // seconds from clip start
  // same rule as subs.hook_dur: ~3 words/s, 1.5-3 s
  const autoHook = $derived(Math.min(3, Math.max(1.5, 1 + 0.3 * (clip?.hook ?? "").split(/\s+/).filter(Boolean).length)))
  const hookDur = $derived(clip?.hook_dur || autoHook)
  let editing = $state(null) // original start key of the word being edited
  let error = $state(null)
  let video = $state(), canvas = $state()
  let lib = $state({ files: {}, url: '' })
  api('sfx_library').then((r) => (lib = r))
  let allKits = $state([]), kitFiles = $state('')
  api('kits_list').then((r) => { allKits = r.kits; kitFiles = r.files_url })
  const kit = $derived(allKits.find((k) => k.id === p?.project.settings.kit) ?? null)
  const kitUrl = (f) => kit && f && kitFiles && `${kitFiles}/${encodeURIComponent(kit.id)}/${encodeURIComponent(f)}`
  const on = (k) => !!kit?.[k] && clip?.brand?.[k] !== false
  const subColor = $derived(kit?.color ?? '#ffffff')
  const subHl = $derived(clip?.brand?.highlight || kit?.highlight || '#FF6B3D')
  const subOutline = $derived(kit?.outline ?? '#000000')
  // layout: clip override → kit → default (same order as render.brand)
  const LAYOUT = { sub_size: 1, sub_y: 0.68, logo_x: 0.805, logo_y: 0.1 }
  const lay = (k) => clip?.brand?.[k] ?? kit?.[k] ?? LAYOUT[k]
  const custom = $derived(Object.keys(LAYOUT).some((k) => clip?.brand?.[k] != null))
  // drag on the preview: moves by the pointer's offset, as a fraction of the frame
  function drag(e, kx, ky) {
    const r = e.currentTarget.closest('.frame').getBoundingClientRect()
    const x0 = e.clientX, y0 = e.clientY, sx = kx && lay(kx), sy = lay(ky)
    const fit = (v, hi) => +Math.min(hi, Math.max(kx === null ? 0.1 : 0, v)).toFixed(3)
    const move = (m) => {
      if (kx) clip.brand[kx] = fit(sx + (m.clientX - x0) / r.width, 1)
      clip.brand[ky] = fit(sy + (m.clientY - y0) / r.height, kx ? 0.95 : 0.98)
    }
    e.preventDefault()
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', () => window.removeEventListener('pointermove', move), { once: true })
  }
  // corner grip: size scales with the pointer's distance from the subtitles' bottom-centre (their anchor)
  function resize(e) {
    e.stopPropagation()
    e.preventDefault()
    const r = e.currentTarget.parentElement.getBoundingClientRect()
    const ax = r.left + r.width / 2, ay = r.bottom
    const d0 = Math.hypot(e.clientX - ax, e.clientY - ay) || 1, s0 = lay('sub_size')
    const move = (m) => (clip.brand.sub_size = +Math.min(2, Math.max(0.5, s0 * Math.hypot(m.clientX - ax, m.clientY - ay) / d0)).toFixed(2))
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', () => window.removeEventListener('pointermove', move), { once: true })
  }
  const sfxUrl = (name) => lib.files[name] && `${lib.url}/${lib.files[name].split('/').map(encodeURIComponent).join('/')}`
  // shortcut: preview volume ignores the render's leveling (effects sound as loud as their files)
  function playSfx(e) {
    const u = sfxUrl(e.name)
    if (!u) return
    const a = new Audio(u)
    a.volume = Math.min(1, 10 ** ((e.vol ?? 0) / 20))
    a.play().catch(() => {})
  }
  function addSfx() {
    clip.sfx = [...clip.sfx, { at: +(clip.start + now).toFixed(2), name: Object.keys(lib.files)[0], vol: 0 }].sort((a, b) => a.at - b.at)
  }
  // what the render will play (cold open + clip) with the current edits, from the same Python code
  let plan = $state(null), planTimer
  $effect(() => {
    if (!clip) return
    const c = $state.snapshot(clip)
    clearTimeout(planTimer)
    planTimer = setTimeout(() => api('clip_plan', ctx.pid, c).then((r) => (plan = r)).catch(() => {}), 250)
  })
  const zoomed = $derived(!!plan?.options.zoom && (clip?.zooms ?? []).some((z) => abs >= z.start && abs < z.end))
  const wordsIn = (a, b) => allWords.filter((w) => w.start >= a && w.start < b).map((w) => w.w).join(' ')
  const tagIcon = { laughter: '😂', applause: '👏', music: '🎵' }
  const wordBefore = (at) => allWords.findLast((w) => w.end <= at + 0.01)?.w ?? ''

  // svelte-ignore state_referenced_locally (App remounts screens when ctx changes)
  api('project', ctx.pid).then((r) => {
    p = r
    clip = structuredClone(r.clips.find((c) => c.id === ctx.clipId) ?? r.clips[0])
    clip.word_edits ??= {}
    clip.sfx ??= [] // null = Claude hasn't added effects yet; editing takes over
    clip.zooms ??= []
    clip.brand ??= {} // per-clip kit switches: { logo, intro, outro, music: false to turn off, highlight, sub_size, sub_y, logo_x, logo_y }
    clip.framing ??= [{ start: 0, end: clip.end - clip.start, mode: 'face', x: 0.5, faces: [] }]
    saved = JSON.stringify(clip)
    format = r.project.settings.formats?.[0] ?? '9x16'
    platform = r.project.settings.safe ?? 'TikTok'
  })

  const dirty = $derived(clip && JSON.stringify(clip) !== saved)
  // Linux: VP9 preview of the clip ±20 s (Qt web view can't play H.264); elsewhere the source itself
  const vsrc = $derived(!p || !clip ? null : clip.preview
    ? { url: `${p.media}/${clip.preview.file}`, off: clip.preview.start, lo: clip.preview.start, hi: clip.preview.end }
    : p.source_file ? { url: `${p.media}/${p.source_file}`, off: 0, lo: 0, hi: p.transcript?.duration ?? p.project.duration ?? Infinity } : null)
  const dur = $derived(clip ? clip.end - clip.start : 0)
  const key = (w) => w.start.toFixed(2) // matches Python f"{start:.2f}" in subs.py

  // Words inside the clip with edits applied (same rule as subs.build_ass)
  const allWords = $derived(p?.transcript?.segments.flatMap((s) => s.words) ?? [])
  const words = $derived(clip ? allWords.filter((w) => w.start >= clip.start - 0.05 && w.end <= clip.end + 0.05)
    .map((w) => ({ ...w, ...clip.word_edits[key(w)], key: key(w) })) : [])
  const shown = $derived(words.filter((w) => w.w))

  // Same grouping as subs.lines: max 4 words, break on pauses and sentence ends
  const lines = $derived.by(() => {
    const out = []
    let cur = []
    for (const w of shown) {
      if (cur.length && (cur.length >= 4 || w.start - cur.at(-1).end > 0.6 || /[.?!]$/.test(cur.at(-1).w))) { out.push(cur); cur = [] }
      cur.push(w)
    }
    if (cur.length) out.push(cur)
    return out
  })
  const abs = $derived(clip ? clip.start + now : 0)
  const line = $derived(lines.find((l) => abs >= l[0].start && abs < (l.at(-1).end + 0.25)) ?? null)
  const curWord = $derived(line?.findLast((w) => abs >= w.start))
  const seg = $derived(clip?.framing.find((s) => now >= s.start && now < s.end) ?? clip?.framing.at(-1))
  const sz = $derived(safeZones[platform])

  // --- preview drawing (mirrors render.py crop math) ---------------------------
  function crop(sw, sh, cx, aspect, maxH) {
    const ch = Math.min(sh, maxH ?? sh, sw / aspect), cw = ch * aspect
    return [Math.min(Math.max(0, cx * sw - cw / 2), sw - cw), (sh - ch) * 0.35, cw, ch]
  }
  function draw() {
    const g = canvas?.getContext('2d')
    if (!g || !video || video.readyState < 2) return
    const W = canvas.width, H = canvas.height, sw = video.videoWidth, sh = video.videoHeight
    g.filter = 'none'
    g.fillStyle = '#000'; g.fillRect(0, 0, W, H)
    g.save()
    if (zoomed) { g.translate(W / 2, H * 0.35); g.scale(1.12, 1.12); g.translate(-W / 2, -H * 0.35) } // render.ZOOM
    if (format === '16x9') {
      const s = Math.min(W / sw, H / sh)
      g.drawImage(video, (W - sw * s) / 2, (H - sh * s) / 2, sw * s, sh * s)
    } else if (seg?.mode === 'face') {
      g.drawImage(video, ...crop(sw, sh, seg.x, W / H), 0, 0, W, H)
    } else if (seg?.mode === 'split') {
      const hh = H / 2, half = Math.min(sh, (sw / 2) * hh / W)
      g.drawImage(video, ...crop(sw, sh, seg.x, W / hh, half), 0, 0, W, hh)
      g.drawImage(video, ...crop(sw, sh, seg.x2, W / hh, half), 0, hh, W, hh)
    } else {
      g.filter = 'blur(12px)'
      const c = Math.max(W / sw, H / sh)
      g.drawImage(video, (W - sw * c) / 2, (H - sh * c) / 2, sw * c, sh * c)
      g.filter = 'none'
      const fh = sh * W / sw
      g.drawImage(video, 0, (H - fh) / 2, W, fh)
    }
    g.restore()
  }

  onMount(() => {
    let raf
    const loop = () => {
      if (video && clip) {
        if (video.currentTime + vsrc.off >= clip.end) { video.currentTime = clip.start - vsrc.off; if (!video.paused) video.play() }
        const prev = now
        now = Math.max(0, video.currentTime + vsrc.off - clip.start)
        // fire effects the playhead just passed (not on seeks)
        if (!video.paused && now > prev && now - prev < 0.5)
          for (const e of clip.sfx) if (e.at - clip.start > prev && e.at - clip.start <= now) playSfx(e)
      }
      draw()
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  })

  function seek(rel) {
    now = Math.min(Math.max(0, rel), dur)
    if (video) video.currentTime = clip.start - vsrc.off + now
  }
  function toggle() {
    if (!video) return
    if (video.paused) { if (now >= dur - 0.05) seek(0); video.play(); playing = true } else { video.pause(); playing = false }
  }

  // --- edits ---------------------------------------------------------------------
  function setTrim(newStart, newEnd) {
    // stay inside the playable range (the preview covers the clip ±20 s; save & render to extend it)
    newStart = Math.max(vsrc?.lo ?? 0, Math.min(newStart, newEnd - 1))
    newEnd = Math.min(vsrc?.hi ?? Infinity, Math.max(newEnd, newStart + 1))
    const shift = newStart - clip.start, nd = newEnd - newStart
    // keep framing on the same source moments: shift, then clip to the new length
    // held edge frames were found for the old edges: drop them
    let f = clip.framing.map(({ hold_head, hold_tail, ...s }) => ({ ...s, start: s.start - shift, end: s.end - shift }))
      .filter((s) => s.end > 0 && s.start < nd).map((s) => ({ ...s, start: Math.max(0, +s.start.toFixed(2)), end: Math.min(nd, +s.end.toFixed(2)) }))
    if (!f.length) f = [{ ...clip.framing[0], start: 0, end: nd }]
    f[0].start = 0
    f.at(-1).end = +nd.toFixed(2)
    clip.start = +newStart.toFixed(2)
    clip.end = +newEnd.toFixed(2)
    clip.framing = f
    seek(Math.min(now, nd))
  }

  function editWord(k, field, value) {
    const orig = words.find((w) => w.key === k)
    clip.word_edits[k] = { ...clip.word_edits[k], [field]: field === 'w' ? value : +value }
    if (field === 'w' && value === orig?.w && Object.keys(clip.word_edits[k]).length === 1) delete clip.word_edits[k]
  }

  function splitSegment() {
    const i = clip.framing.findIndex((s) => now > s.start + 0.2 && now < s.end - 0.2)
    if (i < 0) return
    const s = clip.framing[i], t = +now.toFixed(2)
    clip.framing.splice(i, 1, { ...s, end: t }, { ...s, start: t })
  }
  function mergeNext(i) {
    const [a, b] = clip.framing.slice(i, i + 2)
    clip.framing.splice(i, 2, { ...a, end: b.end })
  }

  async function save(andRender) {
    error = null
    try {
      await api('save_clip', ctx.pid, $state.snapshot(clip))
      saved = JSON.stringify(clip)
      if (andRender) {
        resetJob(ctx.pid)
        await api('start', ctx.pid)
        go('Processing')
      }
    } catch (e) { error = String(e?.message ?? e) }
  }

  function onKey(e) {
    if (e.target.closest('input, textarea, select')) return
    if (e.code === 'Space') { e.preventDefault(); toggle() }
    if (e.key === 'ArrowRight') seek(now + 1)
    if (e.key === 'ArrowLeft') seek(now - 1)
  }

  const personName = (s, x) => {
    const i = s.faces?.indexOf(x) ?? -1
    return i < 0 ? 'Custom' : s.faces.length === 1 ? 'Person' : `Person ${i + 1}${i === 0 ? ' (left)' : i === s.faces.length - 1 ? ' (right)' : ''}`
  }
  const segColor = (s) => s.mode === 'split' ? '#5a3f6b' : s.mode === 'wide' ? '#3f6b52' : ['#6b4f3f', '#3f556b', '#6b6a3f', '#3f6b6a'][Math.max(0, s.faces?.indexOf(s.x) ?? 0) % 4]
</script>

<svelte:window onkeydown={onKey} />

{#if kit?.font_file}
  {@html `<style>@font-face { font-family: "kit-font"; src: url("${kitUrl(kit.font_file)}"); }</style>`}
{/if}
{#if !clip}
  <p class="muted">Loading…</p>
{:else}
<div class="col" style="gap:16px">
  <div class="spread">
    <div>
      <button class="ghost sm" onclick={() => (!dirty || confirm('Leave without saving your changes?')) && go('Review')}>← All clips</button>
      <h1>Clip {clip.id}: {clip.title}</h1>
      <p class="muted">{fmtTime(clip.start)} – {fmtTime(clip.end)} · {dur.toFixed(1)}s · score {clip.score}{dirty ? ' · unsaved changes' : ''}</p>
    </div>
    <div class="row">
      <button disabled={!dirty} onclick={() => { clip = JSON.parse(saved) }}>Undo changes</button>
      <button disabled={!dirty} onclick={() => save(false)}>Save</button>
      <button class="primary" onclick={() => save(true)}>Save & render</button>
    </div>
  </div>
  {#if error}<div class="err">{error}</div>{/if}

  <div class="editor">
    <!-- Preview -->
    <div class="col" style="gap:12px; align-items:center">
      <div class="row">
        {#if (p.project.settings.formats ?? []).length > 1}
          <div class="seg">
            {#each p.project.settings.formats as f}<button class:on={format === f} onclick={() => (format = f)}>{f.replace('x', ':')}</button>{/each}
          </div>
        {/if}
        {#if format === '9x16'}
          <label class="row inline"><input type="checkbox" bind:checked={showSafe} /> Safe zone</label>
          <select bind:value={platform} aria-label="Platform">{#each Object.keys(safeZones) as pl}<option>{pl}</option>{/each}</select>
        {/if}
      </div>

      <div class="frame" class:wide={format === '16x9'}>
        {#if p.media && vsrc}
          <!-- svelte-ignore a11y_media_has_caption -->
          <video bind:this={video} src="{vsrc.url}#t={clip.start - vsrc.off}" preload="auto" class="hidden-video"
            onpause={() => (playing = false)} onplay={() => (playing = true)}></video>
        {/if}
        <canvas bind:this={canvas} width={format === '16x9' ? 640 : 360} height={format === '16x9' ? 360 : 640}></canvas>
        {#if !p.media}<div class="novideo muted small">Video preview appears in the desktop app</div>{/if}

        {#if on('logo')}
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions (sliders in the Style tab do the same) -->
          <img class="logo" src={kitUrl(kit.logo)} alt="" draggable="false" title="Drag to move"
            onpointerdown={(e) => drag(e, 'logo_x', 'logo_y')}
            style="left:{lay('logo_x') * 100}%; top:{lay('logo_y') * 100}%; width:{kit.logo_size * 100}%; opacity:{kit.logo_opacity}" />
        {/if}
        {#if clip.hook && now < hookDur}<div class="hook" style="top:{(format === '9x16' ? sz.top : 5) + 4}%">{clip.hook}</div>{/if}
        {#if line}
          <!-- svelte-ignore a11y_no_static_element_interactions (sliders in the Style tab do the same) -->
          <div class="subs" title="Drag to move" onpointerdown={(e) => drag(e, null, 'sub_y')}
            style="bottom:{(1 - lay('sub_y')) * 100}%; font-size:{(format === '9x16' ? 7 : 4.2) * lay('sub_size')}cqw; color:{subColor}; --o:{subOutline}; --hl:{subHl}{kit?.font_file ? `; font-family:kit-font` : kit ? `; font-family:'${kit.font}'` : ''}">
            {#each line as w}<span class:hl={w === curWord}>{kit && !kit.uppercase ? w.w : w.w.toUpperCase()}</span>{' '}{/each}
            <!-- svelte-ignore a11y_no_static_element_interactions (the size slider in the Style tab does the same) -->
            <span class="grip" title="Drag to resize" onpointerdown={resize}></span>
          </div>
        {/if}
        {#if showSafe && format === '9x16'}
          <div class="safe" style="top:{sz.top}%; bottom:{sz.bottom}%; left:{sz.left}%; right:{sz.right}%"></div>
        {/if}
      </div>

      <div class="row">
        <button onclick={() => seek(0)} aria-label="Back to start">⏮</button>
        <button class="primary play" onclick={toggle} aria-label={playing ? 'Pause' : 'Play'}>{playing ? '❚❚' : '▶'}</button>
        <span class="muted small mono">{now.toFixed(1)}s / {dur.toFixed(1)}s</span>
        <span class="muted small">Space: play/pause · ←/→: 1s</span>
      </div>
    </div>

    <!-- Side panel -->
    <div class="card panel">
      <div class="seg tabs">
        {#each ['Subtitles', 'Framing', 'Cuts', 'Text', 'Sound', 'Style'] as x}<button class:on={tab === x} onclick={() => (tab = x)}>{x}</button>{/each}
      </div>

      {#if tab === 'Subtitles'}
        <p class="muted small">Click a word to fix its text or timing. Empty text removes it.</p>
        <div class="words">
          {#each words as w}
            <button class="chip" class:on={w === curWord || editing === w.key} class:gone={!w.w} class:edited={clip.word_edits[w.key]}
              onclick={() => { editing = w.key; seek(w.start - clip.start) }}>{w.w || '∅'}</button>
          {/each}
        </div>
        {#if editing}
          {@const w = words.find((x) => x.key === editing)}
          {#if w}
            <div class="card col sub">
              <label>Word<input value={w.w} oninput={(e) => editWord(w.key, 'w', e.target.value)} /></label>
              <div class="row">
                <label class="grow">Start (s)<input type="number" step="0.05" value={w.start.toFixed(2)} onchange={(e) => editWord(w.key, 'start', e.target.value)} /></label>
                <label class="grow">End (s)<input type="number" step="0.05" value={w.end.toFixed(2)} onchange={(e) => editWord(w.key, 'end', e.target.value)} /></label>
              </div>
              <div class="row">
                <button class="sm" onclick={() => editWord(w.key, 'w', '')}>Remove word</button>
                <button class="sm" disabled={!clip.word_edits[w.key]} onclick={() => delete clip.word_edits[w.key]}>Reset</button>
                <button class="sm ghost" onclick={() => (editing = null)}>Done</button>
              </div>
            </div>
          {/if}
        {/if}
      {:else if tab === 'Framing'}
        {#if format === '16x9'}
          <p class="muted small">Landscape uses the full frame. Framing applies to 9:16.</p>
        {/if}
        <p class="muted small">Face tracking picked these. Change any segment, or split one at the playhead.</p>
        <div class="col" style="gap:8px; max-height:380px; overflow:auto">
          {#each clip.framing as s, i}
            <div class="fr card" class:cur={s === seg}>
              <div class="spread">
                <button class="ghost sm mono" onclick={() => seek(s.start)}>{s.start.toFixed(1)}–{s.end.toFixed(1)}s</button>
                {#if i < clip.framing.length - 1}<button class="ghost sm" onclick={() => mergeNext(i)} title="Merge with next">⤓ merge</button>{/if}
              </div>
              <div class="seg">
                {#each ['face', 'split', 'wide'] as m}
                  <button class:on={s.mode === m} onclick={() => { s.mode = m; s.x ??= s.faces?.[0] ?? 0.5; if (m === 'split') s.x2 ??= s.faces?.[1] ?? Math.min(1, s.x + 0.4) }}>
                    {m === 'face' ? 'One person' : m === 'split' ? 'Split' : 'Wide'}
                  </button>
                {/each}
              </div>
              {#if s.mode === 'face' || s.mode === 'split'}
                <div class="row wrap">
                  {#each s.faces ?? [] as x}
                    <button class="chip" class:on={s.x === x || (s.mode === 'split' && s.x2 === x)}
                      onclick={() => { if (s.mode === 'face') s.x = x; else { s.x2 = s.x; s.x = x } }}>{personName(s, x)}</button>
                  {/each}
                </div>
                <label>{s.mode === 'split' ? 'Top' : 'Position'}<input type="range" min="0" max="1" step="0.01" bind:value={s.x} /></label>
                {#if s.mode === 'split'}<label>Bottom<input type="range" min="0" max="1" step="0.01" bind:value={s.x2} /></label>{/if}
              {/if}
            </div>
          {/each}
        </div>
        <button class="sm" onclick={splitSegment}>✂ Split segment at playhead</button>
      {:else if tab === 'Cuts'}
        {#if plan}
          <p class="small">Renders as <b>{plan.duration.toFixed(1)}s</b>{plan.pieces.some((x) => x[2] === 'cold') ? ', cold open included' : ''}.</p>
        {/if}
        <h4>Cold open</h4>
        {#if clip.cold_open}
          <label class="row inline"><input type="checkbox" checked={plan?.options.cold_open ?? false} onchange={(e) => (clip.cold_open_on = e.target.checked)} />
            Start with this teaser ({(clip.cold_open.end - clip.cold_open.start).toFixed(1)}s)</label>
          <p class="small">"{wordsIn(clip.cold_open.start, clip.cold_open.end)}"</p>
          <div class="row">
            <button class="sm" onclick={() => seek(clip.cold_open.start - clip.start)}>Jump to it</button>
            <button class="sm" onclick={() => (clip.cold_open = { ...clip.cold_open, start: +(clip.start + now).toFixed(2) })}>Start at playhead</button>
            <button class="sm" onclick={() => (clip.cold_open = { ...clip.cold_open, end: +(clip.start + now).toFixed(2) })}>End at playhead</button>
          </div>
          {#if clip.cold_open.end - clip.cold_open.start < 1 || clip.cold_open.end - clip.cold_open.start > 5}
            <p class="err small">A cold open must be 1-5 seconds long; this one is skipped.</p>
          {/if}
        {:else}
          <p class="muted small">No cold open suggested for this clip.</p>
          <button class="sm" onclick={() => { clip.cold_open = { start: +(clip.start + now).toFixed(2), end: +Math.min(clip.end, clip.start + now + 3).toFixed(2) }; clip.cold_open_on = true }}>Make one from the playhead (3s)</button>
        {/if}

        <h4>Punch-in zooms</h4>
        <label class="row inline"><input type="checkbox" checked={plan?.options.zoom ?? true} onchange={(e) => (clip.zoom_on = e.target.checked)} /> Punch in</label>
        {#each clip.zooms as z, i}
          <div class="row">
            <button class="sm ghost mono" onclick={() => seek(z.start - clip.start)}>{(z.start - clip.start).toFixed(1)}s</button>
            <span class="muted small grow">"{wordsIn(z.start, z.end)}"</span>
            <button class="sm ghost" onclick={() => clip.zooms.splice(i, 1)} aria-label="Remove punch-in">✕</button>
          </div>
        {/each}
        <button class="sm" onclick={() => { const a = +(clip.start + now).toFixed(2); clip.zooms = [...clip.zooms.filter((z) => z.end <= a || z.start >= a + 1.4), { start: a, end: +Math.min(clip.end, a + 1.4).toFixed(2) }].sort((x, y) => x.start - y.start) }}>+ Punch-in at playhead (1.4s)</button>
      {:else if tab === 'Text'}
        <label>Title<input bind:value={clip.title} /></label>
        <label>Hook (on screen, top)<input bind:value={clip.hook} /></label>
        <label>Hook seconds on screen <span class="muted">(empty = auto, {autoHook.toFixed(1)}s)</span>
          <input type="number" min="0.5" max="10" step="0.5" value={clip.hook_dur ?? ''} oninput={(e) => (clip.hook_dur = +e.target.value || null)} /></label>
        <label>Caption<textarea bind:value={clip.caption}></textarea></label>
        <label>Hashtags<input value={clip.hashtags.join(' ')} onchange={(e) => (clip.hashtags = e.target.value.split(/\s+/).filter(Boolean).map((h) => (h.startsWith('#') ? h : '#' + h)))} /></label>
        <button class="sm" onclick={() => navigator.clipboard?.writeText(`${clip.title}\n\n${clip.caption}\n\n${clip.hashtags.join(' ')}`)}>Copy title + caption + hashtags</button>
        {#if clip.reason}<p class="muted small">Why Claude picked it: {clip.reason}</p>{/if}
      {:else if tab === 'Sound'}
        <p class="muted small">Effects play right after the word shown. Playing the clip plays them too. 😂 👏 🎵 on the timeline mark detected laughter, applause and music.</p>
        {#if !Object.keys(lib.files).length}
          <p class="muted small">No sound effects found. Put audio files in <span class="mono">{lib.folder}</span>, named after what they sound like (e.g. "vine boom.mp3").</p>
        {/if}
        {#each clip.sfx as e, i}
          {@const t = e.at - clip.start}
          <div class="sfx" class:out={t < 0 || t >= dur}>
            <div class="row">
              <button class="sm ghost mono" onclick={() => seek(t - 1)} title="Jump to 1s before">{t.toFixed(1)}s</button>
              <span class="muted small grow">after "{wordBefore(e.at)}"{t < 0 || t >= dur ? ' · outside the clip, skipped' : ''}</span>
              <button class="sm" onclick={() => playSfx(e)} aria-label="Play effect">▶</button>
              <button class="sm ghost" onclick={() => clip.sfx.splice(i, 1)} aria-label="Remove effect">✕</button>
            </div>
            <div class="row">
              <select bind:value={e.name} aria-label="Effect">
                {#if !lib.files[e.name]}<option value={e.name}>{e.name} (missing)</option>{/if}
                {#each Object.keys(lib.files) as n}<option value={n}>{n}</option>{/each}
              </select>
              <label class="row inline grow small">Volume<input type="range" min="-12" max="6" step="1" bind:value={e.vol} /> {e.vol > 0 ? '+' : ''}{e.vol} dB</label>
            </div>
            <div class="row">
              <button class="sm" onclick={() => (e.at = +(e.at - 0.1).toFixed(2))}>−0.1s</button>
              <button class="sm" onclick={() => (e.at = +(e.at + 0.1).toFixed(2))}>+0.1s</button>
              <button class="sm" onclick={() => (e.at = +(clip.start + now).toFixed(2))}>Move to playhead</button>
            </div>
          </div>
        {/each}
        <button class="sm" disabled={!Object.keys(lib.files).length} onclick={addSfx}>+ Add effect at playhead</button>
      {:else if !kit}
        {@render layout()}
        <p class="muted small">This project has no brand kit (or its kit was deleted). The kit is chosen when making a new project.</p>
      {:else}
        {@render layout()}
        <p class="muted small">Kit <b>{kit.name}</b>. Switch parts off for this clip only.</p>
        {#each [['logo', 'Logo'], ['intro', 'Intro (9:16 only)'], ['outro', 'Outro (9:16 only)'], ['music', 'Background music']] as [k, label]}
          <label class="row inline"><input type="checkbox" disabled={!kit[k]} checked={on(k)}
            onchange={(e) => { if (e.target.checked) delete clip.brand[k]; else clip.brand[k] = false }} />
            {label}{kit[k] ? '' : ' (not in kit)'}</label>
        {/each}
        <div class="row">
          <label class="row inline">Highlight color<input type="color" value={subHl} oninput={(e) => (clip.brand.highlight = e.target.value)} /></label>
          {#if clip.brand.highlight}<button class="sm ghost" onclick={() => delete clip.brand.highlight}>Use kit color</button>{/if}
        </div>
        <p class="muted small">The preview shows the logo, font and colors. Intro, outro and music are added when rendering.</p>
      {/if}
    </div>
  </div>

  {#snippet layout()}
    <p class="muted small">Drag the subtitles or logo in the preview, or use the sliders. The safe zone is only a guide.</p>
    <label>Subtitle size: {Math.round(lay('sub_size') * 100)}%<input type="range" min="0.5" max="2" step="0.05" value={lay('sub_size')} oninput={(e) => (clip.brand.sub_size = +e.target.value)} /></label>
    <label>Subtitle height: {Math.round(lay('sub_y') * 100)}% from top<input type="range" min="0.1" max="0.98" step="0.01" value={lay('sub_y')} oninput={(e) => (clip.brand.sub_y = +e.target.value)} /></label>
    {#if on('logo')}
      <label>Logo across: {Math.round(lay('logo_x') * 100)}%<input type="range" min="0" max="1" step="0.01" value={lay('logo_x')} oninput={(e) => (clip.brand.logo_x = +e.target.value)} /></label>
      <label>Logo down: {Math.round(lay('logo_y') * 100)}%<input type="range" min="0" max="0.95" step="0.01" value={lay('logo_y')} oninput={(e) => (clip.brand.logo_y = +e.target.value)} /></label>
    {/if}
    {#if custom}<button class="sm ghost" onclick={() => Object.keys(LAYOUT).forEach((k) => delete clip.brand[k])}>{kit ? 'Use kit layout' : 'Reset layout'}</button>{/if}
  {/snippet}

  <!-- Timeline -->
  <div class="card col" style="gap:8px">
    <div class="track" role="slider" tabindex="0" aria-label="Playhead" aria-valuenow={Math.round(now)} aria-valuemin="0" aria-valuemax={Math.round(dur)}
      onclick={(e) => { const r = e.currentTarget.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * dur) }}
      onkeydown={(e) => { if (e.key === 'ArrowRight') seek(now + 1); if (e.key === 'ArrowLeft') seek(now - 1) }}>
      {#each clip.framing as s}
        <div class="fseg" style="left:{(s.start / dur) * 100}%; width:{((s.end - s.start) / dur) * 100}%; background:{segColor(s)}">
          {s.mode === 'face' ? personName(s, s.x) : s.mode}
        </div>
      {/each}
      {#each (p.tags ?? []).filter((g) => g.end > clip.start && g.start < clip.end) as g}
        <div class="tagmark" title="{g.tag} (detected)" style="left:{(Math.max(0, g.start - clip.start) / dur) * 100}%; width:{((Math.min(g.end, clip.end) - Math.max(g.start, clip.start)) / dur) * 100}%">{tagIcon[g.tag]}</div>
      {/each}
      {#each clip.zooms as z}<div class="zoommark" title="punch-in" style="left:{((z.start - clip.start) / dur) * 100}%; width:{((z.end - z.start) / dur) * 100}%"></div>{/each}
      {#each clip.sfx as e}<div class="sfxmark" style="left:{((e.at - clip.start) / dur) * 100}%" title={e.name}></div>{/each}
      <div class="head" style="left:{(now / dur) * 100}%"></div>
    </div>
    <div class="row trim">
      <span class="muted small">Trim</span>
      <button class="sm" onclick={() => setTrim(clip.start - 1, clip.end)}>Start −1s</button>
      <button class="sm" onclick={() => setTrim(clip.start + 1, clip.end)}>Start +1s</button>
      <button class="sm" onclick={() => setTrim(clip.start + now, clip.end)}>Start at playhead</button>
      <span class="grow"></span>
      <button class="sm" onclick={() => setTrim(clip.start, clip.start + now)}>End at playhead</button>
      <button class="sm" onclick={() => setTrim(clip.start, clip.end - 1)}>End −1s</button>
      <button class="sm" onclick={() => setTrim(clip.start, clip.end + 1)}>End +1s</button>
    </div>
  </div>
</div>
{/if}

<style>
  .editor { display: grid; grid-template-columns: 1fr 380px; gap: 16px; align-items: start; }
  .inline { flex-direction: row; gap: 6px; color: var(--text); }
  .mono { font-variant-numeric: tabular-nums; }
  .play { width: 48px; }
  .wrap { flex-wrap: wrap; gap: 6px; }

  .frame { position: relative; height: 600px; aspect-ratio: 9/16; background: #000; border-radius: 12px; overflow: hidden; border: 1px solid var(--line); container-type: size; }
  .frame.wide { height: auto; width: 100%; max-width: 760px; aspect-ratio: 16/9; }
  .frame canvas { width: 100%; height: 100%; display: block; }
  .hidden-video { display: none; }
  .novideo { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; padding: 20px; }
  .hook { position: absolute; left: 10%; right: 14%; text-align: center; font-weight: 800; font-size: 4.2cqw; background: #fff; color: #111; padding: 1.5cqw; border-radius: 6px; }
  .wide .hook { left: 25%; right: 25%; font-size: 2.4cqw; }
  /* hugs the text so the grip sits on its corner; 90% max = the 5% side gap the render uses */
  .subs { left: 50%; transform: translateX(-50%); width: max-content; max-width: 90%; cursor: ns-resize; touch-action: none; user-select: none; position: absolute; text-align: center; font-weight: 900; font-size: 7cqw; color: #fff; text-shadow: 0 0 4px var(--o), 2px 2px 0 var(--o), -2px -2px 0 var(--o), 2px -2px 0 var(--o), -2px 2px 0 var(--o); line-height: 1.15; }
  .wide .subs { left: 10%; right: 10%; font-size: 4.2cqw; }
  .grip { position: absolute; top: -6px; right: -6px; width: 12px; height: 12px; background: #fff; border: 2px solid var(--accent); border-radius: 3px; cursor: nesw-resize; opacity: 0; }
  .frame:hover .grip { opacity: 1; }
  .subs .hl { color: var(--hl); display: inline-block; transform: scale(1.08); }
  .logo { position: absolute; transform: translateX(-50%); cursor: move; touch-action: none; }
  .safe { position: absolute; border: 2px dashed #3ecf8e; pointer-events: none; }

  .panel { display: flex; flex-direction: column; gap: 12px; }
  .tabs { width: 100%; }
  .tabs button { flex: 1; }
  .words { display: flex; flex-wrap: wrap; gap: 6px; max-height: 300px; overflow: auto; }
  .words .chip { cursor: pointer; }
  .chip.gone { opacity: .4; text-decoration: line-through; }
  .chip.edited { border-style: dashed; }
  .sub { background: var(--bg); padding: 12px; }
  .fr { padding: 10px; display: flex; flex-direction: column; gap: 8px; background: var(--bg); }
  .fr.cur { border-color: var(--accent); }

  .sfx { border: 1px solid var(--line); border-radius: 6px; padding: 8px; display: flex; flex-direction: column; gap: 6px; }
  .sfx.out { opacity: 0.5; }
  .tagmark { position: absolute; bottom: 0; height: 14px; font-size: 10px; line-height: 14px; background: #ffffff22; border-radius: 3px; z-index: 1; pointer-events: none; overflow: hidden; }
  .zoommark { position: absolute; top: 0; height: 4px; background: #5ac8fa; z-index: 1; pointer-events: none; }
  h4 { margin: 8px 0 0; }
  .sfxmark { position: absolute; top: 0; width: 2px; height: 10px; background: #ffcc33; z-index: 1; pointer-events: none; }
  .track { position: relative; height: 40px; background: var(--bg); border-radius: 6px; cursor: pointer; overflow: hidden; }
  .fseg { position: absolute; top: 4px; bottom: 4px; border-radius: 4px; font-size: 11px; padding: 0 6px; display: flex; align-items: center; overflow: hidden; white-space: nowrap; border-left: 2px solid var(--bg); }
  .head { position: absolute; top: 0; bottom: 0; width: 2px; background: var(--accent); }
  .trim { flex-wrap: wrap; gap: 8px; }
</style>
