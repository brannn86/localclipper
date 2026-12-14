<script>
  import { models } from '../mock.js'
  import { api } from '../api.svelte.js'
  let info = $state(null)
  api('info').then((i) => (info = i))
</script>

<div class="col" style="gap:20px; max-width:800px">
  <div><h1>Settings</h1><p class="muted">Detected on this machine.</p></div>

  <div class="card col">
    <h3>Hardware</h3>
    {#if info}
      <div class="kv"><span>Platform</span><b>{info.platform}</b></div>
      <div class="kv"><span>Transcription</span><b>{info.whisper} · {info.device.toUpperCase()} ({info.compute_type})</b></div>
      <div class="kv"><span>Video encoder</span><b>{info.encoder}</b></div>
    {:else}
      <p class="muted">Checking…</p>
    {/if}
  </div>

  <div class="card col">
    <h3>Whisper models</h3>
    <p class="muted small">Downloaded automatically the first time a model is used.</p>
    {#each models as m}
      <div class="spread"><div><b>{m.label}</b> <span class="muted small">{m.size} · {m.note}</span></div></div>
    {/each}
  </div>

  <div class="card col">
    <h3>Tools</h3>
    {#if info}
      <div class="kv"><span>Claude Code</span><b>{info.claude ? 'found' : 'not found: install it and run `claude` once to log in'}</b></div>
      <div class="kv"><span>ffmpeg</span><b>{info.ffmpeg ? 'found' : 'not found: install ffmpeg'}</b></div>
      <div class="kv"><span>Projects folder</span><b class="mono">{info.projects_dir}</b></div>
    {/if}
  </div>
</div>

<style>
  .kv { display: flex; gap: 12px; align-items: center; }
  .kv span { width: 140px; color: var(--muted); flex: none; }
  .mono { font-family: ui-monospace, monospace; font-size: 12px; }
</style>
