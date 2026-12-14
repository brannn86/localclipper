<script>
  import { api, resetJob, fmtTime } from '../api.svelte.js'
  import ClaudeGuide from '../ClaudeGuide.svelte'
  let { go, ctx } = $props()
  let p = $state(null)
  let error = $state(null)
  let repicking = $state(false)
  let guide = $state('')
  let claudeModel = $state('sonnet')

  function openRepick() {
    guide = p.project.settings.guide ?? ''
    claudeModel = p.project.settings.claude_model ?? 'sonnet'
    repicking = true
  }

  async function repick() {
    const edited = p.outputs.length || p.clips.some((c) => c.word_edits && Object.keys(c.word_edits).length)
    if (!confirm(`Ask Claude for new clips?${edited ? ' This replaces the current clips, your edits and rendered files.' : ' This replaces the current clips.'}`)) return
    error = null
    try {
      resetJob(ctx.pid)
      await api('repick', ctx.pid, guide, claudeModel)
      go('Processing')
    } catch (e) { error = String(e?.message ?? e) }
  }

  // svelte-ignore state_referenced_locally (App remounts screens when ctx changes)
  api('project', ctx.pid).then((r) => (p = r))

  const clips = $derived(p?.clips ?? [])
  const count = $derived(clips.filter((c) => c.selected).length)
  const formats = $derived(p?.project.settings.formats ?? ['9x16'])
  const out = (c, f) => `clip${String(c.id).padStart(2, '0')}_${f}.mp4`
  const missing = $derived(clips.filter((c) => c.selected && formats.some((f) => !p.outputs.includes(out(c, f)))).length)

  async function render() {
    error = null
    try {
      await api('set_selected', ctx.pid, clips.filter((c) => c.selected).map((c) => c.id))
      resetJob(ctx.pid)
      await api('start', ctx.pid)
      go('Processing')
    } catch (e) { error = String(e?.message ?? e) }
  }
</script>

{#if !p}
  <p class="muted">Loading…</p>
{:else if !p.clips}
  <div class="col">
    <p>No clips yet: processing didn't finish.</p>
    <div><button class="primary" onclick={() => go('Processing')}>Go to processing</button></div>
  </div>
{:else}
<div class="col" style="gap:20px">
  <div class="spread">
    <div>
      <button class="ghost sm" onclick={() => go('Home')}>← Projects</button>
      <h1>{p.project.title}</h1>
      <p class="muted">{clips.length} moments picked by Claude · {formats.join(' + ').replaceAll('x', ':')}{p.transcript ? ` · ${p.transcript.lang} · ${p.transcript.model}` : ''}</p>
      {#if p.project.settings.guide}<p class="muted small guide">Claude ({p.project.settings.claude_model ?? 'sonnet'}) was told: “{p.project.settings.guide}”</p>{/if}
    </div>
    <div class="row">
      <button onclick={() => (repicking ? (repicking = false) : openRepick())}>↻ Re-pick with Claude</button>
      <button onclick={() => api('open_folder', ctx.pid)}>Open output folder</button>
      <button class="primary" disabled={!missing} onclick={render}>
        {missing ? `Render ${missing} clip${missing > 1 ? 's' : ''}` : count ? 'All selected rendered' : 'Nothing selected'}
      </button>
    </div>
  </div>
  {#if error}<div class="err">{error}</div>{/if}

  {#if repicking}
    <div class="card col">
      <h3>Re-pick clips</h3>
      <p class="muted small">Keeps the video and transcript; only asks Claude again (about a minute).</p>
      <ClaudeGuide bind:guide bind:model={claudeModel} />
      <div class="row"><button class="primary" onclick={repick}>Re-pick clips</button><button class="ghost" onclick={() => (repicking = false)}>Cancel</button></div>
    </div>
  {/if}

  <div class="grid">
    {#each p.clips as c}
      {@const done = p.outputs.includes(out(c, formats[0]))}
      <div class="clip card" class:sel={c.selected}>
        <button class="thumb v" class:wide={formats[0] === '16x9'} onclick={() => go('Editor', { clipId: c.id })} aria-label="Edit clip {c.id}">
          {#if p.media && c.preview}
            <video src="{p.media}/{c.preview.file}#t={c.start - c.preview.start + 1}" preload="metadata" muted class="src"></video>
          {:else if p.media && done}
            <video src="{p.media}/out/{out(c, formats[0])}#t=0.5" preload="metadata" muted></video>
          {:else if p.media && p.source_file}
            <video src="{p.media}/{p.source_file}#t={c.start + 1}" preload="metadata" muted class="src"></video>
          {/if}
          <span class="score">{c.score}</span>
          <span class="play">▶</span>
          <span class="len">{Math.round(c.end - c.start)}s</span>
          {#if done}<span class="ok-tag">rendered</span>{/if}
        </button>
        <div class="col" style="gap:6px">
          <b class="title">{c.title}</b>
          <span class="muted small">{fmtTime(c.start)} – {fmtTime(c.end)}</span>
          <div class="tags">{#each c.hashtags as h}<span class="chip">{h}</span>{/each}</div>
        </div>
        <div class="spread">
          <label class="row sel-l"><input type="checkbox" bind:checked={c.selected} /> Render</label>
          <button class="sm" onclick={() => go('Editor', { clipId: c.id })}>Edit</button>
        </div>
      </div>
    {/each}
  </div>
</div>
{/if}

<style>
  .guide { max-width: 700px; margin-top: 4px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 14px; }
  .clip { padding: 10px; display: flex; flex-direction: column; gap: 10px; opacity: .6; }
  .clip.sel { opacity: 1; border-color: #3a4150; }
  .v { aspect-ratio: 9/16; width: 100%; position: relative; border: 0; padding: 0; overflow: hidden; }
  .v.wide { aspect-ratio: 16/9; }
  .v video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .v video.src { opacity: .55; }
  .v:hover .play { color: var(--accent); }
  .play { font-size: 28px; position: relative; }
  .score { position: absolute; top: 8px; left: 8px; background: var(--accent); color: #fff; font-weight: 700; font-size: 12px; padding: 2px 8px; border-radius: 6px; }
  .len { position: absolute; bottom: 8px; right: 8px; background: #000a; font-size: 12px; padding: 2px 6px; border-radius: 4px; color: var(--text); }
  .ok-tag { position: absolute; bottom: 8px; left: 8px; background: #3ecf8ecc; color: #062; font-size: 11px; padding: 2px 6px; border-radius: 4px; font-weight: 600; }
  .title { line-height: 1.3; }
  .tags { display: flex; flex-wrap: wrap; gap: 4px; }
  .sel-l { flex-direction: row; gap: 6px; color: var(--text); }
</style>
