<script>
  import { models, languages } from '../mock.js'
  import { api, resetJob } from '../api.svelte.js'
  import ClaudeGuide from '../ClaudeGuide.svelte'
  let { go, ctx } = $props()

  // svelte-ignore state_referenced_locally (App remounts screens when ctx changes)
  const source = ctx.source
  const isUrl = /^https?:\/\//.test(source ?? '')
  const name = isUrl ? source : source?.split(/[\\/]/).pop()

  let kit = $state(null) // kit id, or null for none
  let kits = $state([])
  api('kits_list').then((r) => { kits = r.kits; kit = kits[0]?.id ?? null })
  let model = $state('large-v3-turbo')
  let lang = $state('id')
  let count = $state(8)
  let minLen = $state(30)
  let maxLen = $state(60)
  let vertical = $state(true)
  let landscape = $state(false)
  let platform = $state('TikTok')
  let guide = $state('')
  let claudeModel = $state('sonnet')
  let useSfx = $state(true)
  let zoom = $state(true)
  let coldOpen = $state(false)
  let sfxCount = $state(0)
  api('sfx_library').then((r) => (sfxCount = Object.keys(r.files).length))
  let info = $state(null)
  let error = $state(null)
  let starting = $state(false)

  api('info').then((i) => (info = i))

  // Rough minutes of transcription per hour of video (PLAN.md estimates)
  const perHour = { cuda: { small: 1, 'large-v3-turbo': 3, 'large-v3': 5 }, metal: { small: 3, 'large-v3-turbo': 15, 'large-v3': 25 },
                    cpu: { small: 10, 'large-v3-turbo': 35, 'large-v3': 70 } }
  const valid = $derived(source && (vertical || landscape) && minLen >= 5 && maxLen > minLen)

  async function start() {
    starting = true
    error = null
    try {
      const formats = [vertical && '9x16', landscape && '16x9'].filter(Boolean)
      const pid = await api('create_project', source, { clips: count, min_len: minLen, max_len: maxLen, model, lang, formats, safe: platform, guide, claude_model: claudeModel, sfx: useSfx, kit, zoom, cold_open: coldOpen })
      resetJob(pid)
      go('Processing', { pid })
    } catch (e) {
      error = String(e?.message ?? e)
      starting = false
    }
  }
</script>

{#if !source}
  <p class="muted">No video chosen. <button class="sm" onclick={() => go('Home')}>Pick one</button></p>
{:else}
<div class="col" style="gap:20px; max-width:900px">
  <div>
    <button class="ghost sm" onclick={() => go('Home')}>← Back</button>
    <h1>New project</h1>
    <p class="muted">{isUrl ? 'YouTube: ' : ''}{name}</p>
  </div>

  <div class="card col">
    <h3>Brand kit</h3>
    <div class="kits">
      <button class="kit" class:on={kit === null} onclick={() => (kit = null)}>
        <span class="sw" style="background:transparent"></span>
        <div><b>No kit</b><div class="muted small">Default subtitles only</div></div>
      </button>
      {#each kits as k}
        <button class="kit" class:on={kit === k.id} onclick={() => (kit = k.id)}>
          <span class="sw" style="background:{k.highlight}"></span>
          <div><b>{k.name}</b><div class="muted small">{[k.logo && 'logo', (k.intro || k.outro) && 'intro/outro', k.music && 'music'].filter(Boolean).join(' · ') || k.font}</div></div>
        </button>
      {/each}
      <button class="kit add" onclick={() => go('Kits')}>+ New kit</button>
    </div>
  </div>

  <div class="card col">
    <h3>Transcription</h3>
    <div class="row">
      <label class="grow">Whisper model
        <select bind:value={model}>
          {#each models as m}<option value={m.id}>{m.label} — {m.note} ({m.size})</option>{/each}
        </select>
      </label>
      <label class="grow">Language
        <select bind:value={lang}>
          {#each languages as l}<option value={l.id}>{l.label}</option>{/each}
        </select>
      </label>
    </div>
    {#if info}
      <p class="muted small">On this machine ({info.device.toUpperCase()}): about {perHour[info.device]?.[model] ?? '?'} min of transcription per hour of video. First use downloads the model.</p>
    {/if}
  </div>

  <div class="card col">
    <h3>Clips</h3>
    <div class="row" style="align-items:flex-end">
      <label class="grow">Number of clips: <b style="color:var(--text)">{count}</b>
        <input type="range" min="1" max="20" bind:value={count} />
      </label>
      <label>Min length (s)<input type="number" min="5" max={maxLen - 1} bind:value={minLen} style="width:100px" /></label>
      <label>Max length (s)<input type="number" min={minLen + 1} max="180" bind:value={maxLen} style="width:100px" /></label>
    </div>
  </div>

  <div class="card col">
    <h3>Picking moments</h3>
    <ClaudeGuide bind:guide bind:model={claudeModel} />
    <label class="row check"><input type="checkbox" bind:checked={useSfx} disabled={!sfxCount} />
      Add sound effects from my library <span class="muted small">({sfxCount ? `${sfxCount} found` : 'none yet: put files in ~/LocalClipper/sfx'})</span></label>
  </div>

  <div class="card col">
    <h3>Output</h3>
    <div class="row">
      <label class="row check"><input type="checkbox" bind:checked={vertical} /> Vertical 9:16 (face tracked)</label>
      <label class="row check"><input type="checkbox" bind:checked={landscape} /> Landscape 16:9</label>
    </div>
    <label class="row check"><input type="checkbox" bind:checked={zoom} /> Punch-in zoom on key words</label>
    <label class="row check"><input type="checkbox" bind:checked={coldOpen} /> Cold open: start with the clip's best 2-4 seconds as a teaser</label>
    {#if vertical}
      <div class="row">
        <span class="muted small">Safe zone</span>
        <div class="seg">
          {#each ['TikTok', 'Reels', 'Shorts'] as p}
            <button class:on={platform === p} onclick={() => (platform = p)}>{p}</button>
          {/each}
        </div>
      </div>
    {/if}
  </div>

  {#if error}<div class="err">{error}</div>{/if}
  <div class="spread">
    <p class="muted small">Claude writes a title, hook, caption and hashtags for each clip.</p>
    <button class="primary" disabled={!valid || starting} onclick={start}>{starting ? 'Starting…' : 'Start processing →'}</button>
  </div>
</div>
{/if}

<style>
  .kits { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
  .kit { display: flex; gap: 10px; align-items: center; text-align: left; padding: 12px; }
  .kit.on { border-color: var(--accent); background: var(--accent-soft); }
  .kit.add { justify-content: center; color: var(--muted); border-style: dashed; }
  .sw { width: 26px; height: 26px; border-radius: 6px; border: 1px solid var(--line); flex: none; }
  .check { flex-direction: row; color: var(--text); font-size: 14px; gap: 8px; }
</style>
