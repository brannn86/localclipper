<script>
  import { models } from '../mock.js'
  import { api } from '../api.svelte.js'
  let info = $state(null)
  let checks = $state(null)
  let wm = $state(null) // { models: {id: downloaded}, download: {model, frac, error, done} }
  let yt = $state({ busy: false, msg: '', err: '' })

  api('info').then((i) => (info = i))
  const recheck = () => api('checks').then((c) => (checks = c))
  recheck()

  async function refreshModels() {
    wm = await api('whisper_models')
    const d = wm?.download
    if (d?.model && !d.done && !d.error) setTimeout(refreshModels, 500)
    else if (d?.done) recheck()
  }
  refreshModels()

  async function download(id) {
    try { await api('download_model', id) } catch (e) { wm.download = { model: id, error: String(e?.message ?? e) } ; return }
    refreshModels()
  }

  async function updateYtdlp() {
    yt = { busy: true, msg: '', err: '' }
    try {
      const r = await api('update_ytdlp')
      yt = { busy: false, msg: r.updated ? `Updated to ${r.version}.` : `Already the newest (${r.version}).`, err: '' }
      recheck()
    } catch (e) { yt = { busy: false, msg: '', err: String(e?.message ?? e) } }
  }

  let claudeMsg = $state('')
  async function claude(install) {
    try {
      await api('claude_terminal', install)
      claudeMsg = 'A terminal opened. When Claude Code says you are logged in, close it and click Check again.'
    } catch (e) { claudeMsg = String(e?.message ?? e) }
  }

  const icon = { ok: '✓', info: 'i', warn: '!', error: '✕' }
</script>

<div class="col" style="gap:20px; max-width:800px">
  <div><h1>Settings</h1><p class="muted">Detected on this machine.</p></div>

  <div class="card col">
    <div class="spread"><h3>Checks</h3><button class="ghost sm" onclick={recheck}>Check again</button></div>
    {#if checks}
      {#each checks as c}
        <div class="check {c.level}">
          <span class="ic">{icon[c.level]}</span>
          <div class="grow"><b>{c.title}</b>{#if c.text}<div class="muted small">{c.text}</div>{/if}</div>
          {#if c.id === 'claude-install' || c.id === 'claude-login'}
            <button class="sm primary" onclick={() => claude(c.id === 'claude-install')}>{c.id === 'claude-install' ? 'Install' : 'Log in'}</button>
          {/if}
          {#if c.id === 'ytdlp'}<button class="sm" disabled={yt.busy} onclick={updateYtdlp}>{yt.busy ? 'Updating…' : 'Update yt-dlp'}</button>{/if}
        </div>
      {/each}
      {#if claudeMsg}<p class="small">{claudeMsg}</p>{/if}
      {#if yt.msg}<p class="small">{yt.msg}</p>{/if}
      {#if yt.err}<div class="err">{yt.err}</div>{/if}
    {:else}
      <p class="muted">Checking…</p>
    {/if}
  </div>

  <div class="card col">
    <h3>Hardware</h3>
    {#if info}
      <div class="kv"><span>Platform</span><b>{info.platform}</b></div>
      <div class="kv"><span>Transcription</span><b>{info.whisper} · {info.device.toUpperCase()} ({info.compute_type})</b></div>
      <div class="kv"><span>Video encoder</span><b>{info.encoder}</b></div>
      <div class="kv"><span>Projects folder</span><b class="mono">{info.projects_dir}</b></div>
    {:else}
      <p class="muted">Checking…</p>
    {/if}
  </div>

  <div class="card col">
    <h3>Whisper models</h3>
    <p class="muted small">A model downloads the first time a job uses it. Download one here to have it ready.</p>
    {#each models as m}
      {@const dl = wm?.download?.model === m.id ? wm.download : null}
      <div class="spread">
        <div><b>{m.label}</b> <span class="muted small">{m.size} · {m.note}</span></div>
        {#if dl && !dl.done && !dl.error}
          <div class="row small" style="width:220px">
            <div class="bar grow" role="progressbar" aria-label="Downloading {m.label}" aria-valuenow={Math.round(dl.frac * 100)}><div style="width:{dl.frac * 100}%"></div></div>
            {Math.round(dl.frac * 100)}%
          </div>
        {:else if wm?.models[m.id]}
          <span class="muted small">✓ Downloaded</span>
        {:else if wm}
          <button class="sm" disabled={wm.download?.model && !wm.download.done && !wm.download.error} onclick={() => download(m.id)}>Download</button>
        {/if}
      </div>
      {#if dl?.error}<div class="err">{dl.error}</div>{/if}
    {/each}
  </div>
</div>

<style>
  .kv { display: flex; gap: 12px; align-items: center; }
  .kv span { width: 140px; color: var(--muted); flex: none; }
  .mono { font-family: ui-monospace, monospace; font-size: 12px; }
  .check { display: flex; gap: 12px; align-items: center; padding: 4px 0; }
  .ic { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: 12px; font-weight: 700; flex: none; background: var(--line); }
  .check.ok .ic { color: var(--ok); }
  .check.warn .ic { background: #f5a52433; color: #f5a524; }
  .check.error .ic { background: #e5484d33; color: #e5484d; }
</style>
