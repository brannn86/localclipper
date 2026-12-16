<script>
  import { api, fmtTime } from '../api.svelte.js'
  let { go } = $props()
  let url = $state('')
  let dragging = $state(false)
  let projects = $state(null)
  let problems = $state([])

  api('list_projects').then((p) => (projects = p))
  api('checks').then((c) => (problems = (c ?? []).filter((x) => x.level === 'error' || x.level === 'warn')))

  async function browse() {
    const path = await api('choose_video')
    if (path) go('Setup', { source: path })
  }

  function drop(e) {
    e.preventDefault()
    dragging = false
    // pywebview adds the real path to dropped files; plain browsers don't expose it
    const path = e.dataTransfer.files[0]?.pywebviewFullPath
    path ? go('Setup', { source: path }) : browse()
  }

  const validUrl = $derived(/^https?:\/\/\S+$/.test(url.trim()))

  function open(p) {
    if (p.status === 'Running' || p.status === 'Incomplete') go('Processing', { pid: p.id })
    else go('Review', { pid: p.id })
  }
</script>

<div class="col" style="gap:24px; max-width:1000px">
  {#each problems as p}
    <div class="problem {p.level}" role="alert">
      <div class="grow"><b>{p.title}</b><div class="small">{p.text}</div></div>
      <button class="sm" onclick={() => go('Settings')}>Settings</button>
    </div>
  {/each}

  <div>
    <h1>New clips</h1>
    <p class="muted">Drop a video or paste a YouTube link to start.</p>
  </div>

  <div class="drop" class:dragging role="button" tabindex="0"
    ondragover={(e) => { e.preventDefault(); dragging = true }}
    ondragleave={() => (dragging = false)}
    ondrop={drop}
    onclick={browse}
    onkeydown={(e) => e.key === 'Enter' && browse()}>
    <div class="big">⇪</div>
    <p><b>Drop a video here</b> or click to browse</p>
    <p class="muted small">MP4, MOV, MKV, WEBM</p>
  </div>

  <form class="row" onsubmit={(e) => { e.preventDefault(); if (validUrl) go('Setup', { source: url.trim() }) }}>
    <input class="grow" placeholder="Paste a YouTube link…" bind:value={url} aria-label="YouTube link" />
    <button class="primary" disabled={!validUrl}>Use this link</button>
  </form>

  <div>
    <h3>Recent projects</h3>
    {#if projects === null}
      <p class="muted">Loading…</p>
    {:else if !projects.length}
      <p class="muted">No projects yet.</p>
    {:else}
      <div class="list">
        {#each projects as p}
          <button class="proj" onclick={() => open(p)}>
            <div class="thumb t">▶</div>
            <div class="grow">
              <div><b>{p.title}</b></div>
              <div class="muted small">{p.source.split(/[\\/]/).pop()}{p.duration ? ` · ${fmtTime(p.duration)}` : ''}</div>
            </div>
            <span class="muted small">{p.clips} clips{p.rendered ? ` · ${p.rendered} files` : ''}</span>
            <span class="chip" class:on={p.status !== 'Rendered'}>{p.status}</span>
          </button>
        {/each}
      </div>
    {/if}
  </div>
</div>

<style>
  .drop { border: 2px dashed var(--line); border-radius: 14px; padding: 48px; text-align: center; display: flex; flex-direction: column; gap: 6px; cursor: pointer; transition: .15s; }
  .drop:hover, .drop.dragging { border-color: var(--accent); background: var(--accent-soft); }
  .big { font-size: 36px; color: var(--accent); }
  .problem { display: flex; gap: 12px; align-items: center; border-radius: 10px; padding: 10px 14px; border: 1px solid #f5a524; background: #f5a52418; }
  .problem.error { border-color: #e5484d; background: #e5484d22; }
  .list { display: flex; flex-direction: column; gap: 8px; }
  .proj { display: flex; gap: 14px; align-items: center; text-align: left; padding: 10px; background: var(--panel); }
  .t { width: 96px; height: 54px; flex: none; }
</style>
