<script>
  import { api } from '../api.svelte.js'

  let list = $state([])
  let filesUrl = $state('')
  let kit = $state(null) // the kit being edited (settings saved with Save; files saved at once)
  let saved = $state('')
  let error = $state(null)
  let bust = $state(Date.now()) // kit files keep their names: bust the browser cache after a change

  const dirty = $derived(kit && JSON.stringify(kit) !== saved)
  const fileUrl = (k, f) => f && filesUrl && `${filesUrl}/${encodeURIComponent(k.id)}/${encodeURIComponent(f)}?v=${bust}`

  async function load(selectId) {
    const r = await api('kits_list')
    list = r.kits
    filesUrl = r.files_url
    open(list.find((k) => k.id === selectId) ?? list[0] ?? null)
  }
  function open(k) {
    if (dirty && !confirm('Discard unsaved changes to this kit?')) return
    kit = k && structuredClone($state.snapshot(k))
    saved = JSON.stringify(kit)
    error = null
  }
  const run = async (f) => { error = null; try { return await f() } catch (e) { error = String(e?.message ?? e) } }

  async function create() {
    if (dirty && !confirm('Discard unsaved changes to this kit?')) return
    const k = await run(() => api('kit_save', { name: 'New kit' }))
    if (k) { saved = ''; kit = null; await load(k.id) }
  }
  async function save() {
    const k = await run(() => api('kit_save', $state.snapshot(kit)))
    if (k) { kit = k; saved = JSON.stringify(k); list = list.map((x) => (x.id === k.id ? k : x)) }
  }
  async function remove() {
    if (!confirm(`Delete the kit "${kit.name}" and its files? Projects using it will render without a kit.`)) return
    await run(() => api('kit_delete', kit.id))
    if (!error) { saved = ''; kit = null; await load() }
  }
  // file slots are copied into the kit right away; keep unsaved edits to the other fields
  async function slot(name, clear) {
    const k = await run(() => api(clear ? 'kit_clear_file' : 'kit_choose_file', kit.id, name))
    if (!k) return
    const was = JSON.parse(saved)
    for (const f of [name, 'font']) { kit[f] = k[f]; was[f] = k[f] }
    saved = JSON.stringify(was)
    list = list.map((x) => (x.id === k.id ? { ...x, [name]: k[name], font: k.font } : x))
    bust = Date.now()
  }

  const t = (s) => (kit?.uppercase ? s.toUpperCase() : s)

  load()
</script>

<div class="col" style="gap:20px">
  <div class="spread">
    <div><h1>Brand kits</h1><p class="muted">Logo, subtitle font and colors, intro/outro and background music applied to every clip.</p></div>
    <button class="primary" onclick={create}>+ New kit</button>
  </div>
  {#if error}<div class="err">{error}</div>{/if}

  {#if !list.length}
    <div class="card"><p class="muted">No kits yet. Make one to put your logo, font and intro/outro on every clip.</p></div>
  {:else}
  <div class="layout">
    <div class="col" style="gap:8px">
      {#each list as k}
        <button class="kit" class:on={kit?.id === k.id} onclick={() => open(k)}>
          <span class="sw" style="background:{k.highlight}"></span>
          <div class="grow"><b>{k.name}</b><div class="muted small">{k.font}</div></div>
        </button>
      {/each}
    </div>

    {#if kit}
      {#key kit.id}
      <div class="col">
        {#if kit.font_file}
          {@html `<style>@font-face { font-family: "kit-${kit.id}"; src: url("${fileUrl(kit, kit.font_file)}"); }</style>`}
        {/if}
        <div class="card col">
          <div class="spread">
            <label class="grow">Name<input bind:value={kit.name} /></label>
            <div class="row" style="align-self:end">
              <button class="sm" onclick={remove}>Delete kit</button>
              <button class="sm" disabled={!dirty} onclick={() => (kit = JSON.parse(saved))}>Undo</button>
              <button class="sm primary" disabled={!dirty} onclick={save}>Save</button>
            </div>
          </div>
        </div>

        <div class="two">
          <div class="card col">
            <h3>Logo</h3>
            {#if kit.logo}
              <div class="logo-box"><img src={fileUrl(kit, kit.logo)} alt="Logo" /></div>
              <div class="row"><button class="sm" onclick={() => slot('logo')}>Replace</button><button class="sm ghost" onclick={() => slot('logo', true)}>Remove</button></div>
            {:else}
              <button class="slot" onclick={() => slot('logo')}>Choose logo (PNG with transparency)</button>
            {/if}
            <label>Across: {Math.round(kit.logo_x * 100)}% (centre of the logo)<input type="range" min="0" max="1" step="0.01" bind:value={kit.logo_x} /></label>
            <label>Down: {Math.round(kit.logo_y * 100)}% (top of the logo)<input type="range" min="0" max="0.95" step="0.01" bind:value={kit.logo_y} /></label>
            <label>Size: {Math.round(kit.logo_size * 100)}% of the width<input type="range" min="0.05" max="0.4" step="0.01" bind:value={kit.logo_size} /></label>
            <label>Opacity: {Math.round(kit.logo_opacity * 100)}%<input type="range" min="0.1" max="1" step="0.05" bind:value={kit.logo_opacity} /></label>
          </div>

          <div class="card col">
            <h3>Subtitles</h3>
            <div class="row">
              <span class="grow"><b>{kit.font}</b><span class="muted small">{kit.font_file ? '' : ' (must be installed on this computer)'}</span></span>
              <button class="sm" onclick={() => slot('font_file')}>{kit.font_file ? 'Replace font' : 'Choose font file'}</button>
              {#if kit.font_file}<button class="sm ghost" onclick={() => slot('font_file', true)}>Remove</button>{/if}
            </div>
            <div class="row">
              <label class="grow">Text<input type="color" bind:value={kit.color} /></label>
              <label class="grow">Highlight<input type="color" bind:value={kit.highlight} /></label>
              <label class="grow">Outline<input type="color" bind:value={kit.outline} /></label>
            </div>
            <label class="row inline"><input type="checkbox" bind:checked={kit.uppercase} /> UPPERCASE</label>
            <label>Size: {Math.round(kit.sub_size * 100)}%<input type="range" min="0.5" max="2" step="0.05" bind:value={kit.sub_size} /></label>
            <label>Height: {Math.round(kit.sub_y * 100)}% from top<input type="range" min="0.1" max="0.98" step="0.01" bind:value={kit.sub_y} /></label>
            <div class="preview" style="font-family:{kit.font_file ? `kit-${kit.id}` : `'${kit.font}'`}; color:{kit.color}; --o:{kit.outline}">
              {t('kopi kita')} <span style="color:{kit.highlight}">{t('enak')}</span> {t('banget')}
            </div>
          </div>

          <div class="card col">
            <h3>Intro / Outro</h3>
            <p class="muted small">Vertical videos, added to 9:16 clips only, with a 0.3 s crossfade. Landscape clips go without.</p>
            {#each [['intro', 'Intro'], ['outro', 'Outro']] as [s, label]}
              <div class="row">
                <span class="grow">{label}: {#if kit[s]}<b>{kit[s]}</b>{:else}<span class="muted">none</span>{/if}</span>
                <button class="sm" onclick={() => slot(s)}>{kit[s] ? 'Replace' : 'Choose video'}</button>
                {#if kit[s]}<button class="sm ghost" onclick={() => slot(s, true)}>Remove</button>{/if}
              </div>
            {/each}
          </div>

          <div class="card col">
            <h3>Background music</h3>
            <p class="muted small">Optional. Loops under the whole clip, quietly below the voice.</p>
            <div class="row">
              <span class="grow">{#if kit.music}<b>{kit.music}</b>{:else}<span class="muted">none</span>{/if}</span>
              <button class="sm" onclick={() => slot('music')}>{kit.music ? 'Replace' : 'Choose audio'}</button>
              {#if kit.music}<button class="sm ghost" onclick={() => slot('music', true)}>Remove</button>{/if}
            </div>
            {#if kit.music}
              <audio controls src={fileUrl(kit, kit.music)} style="width:100%"></audio>
              <label>Music volume: {kit.music_vol > 0 ? '+' : ''}{kit.music_vol} dB (0 = default, well under the voice)
                <input type="range" min="-24" max="12" step="1" bind:value={kit.music_vol} /></label>
            {/if}
          </div>
        </div>
      </div>
      {/key}
    {/if}
  </div>
  {/if}
</div>

<style>
  .layout { display: grid; grid-template-columns: 240px 1fr; gap: 16px; align-items: start; }
  .kit { display: flex; gap: 10px; align-items: center; text-align: left; padding: 12px; }
  .kit.on { border-color: var(--accent); background: var(--accent-soft); }
  .sw { width: 26px; height: 26px; border-radius: 6px; border: 1px solid var(--line); flex: none; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .slot { border: 2px dashed var(--line); border-radius: 8px; padding: 16px; text-align: center; color: var(--muted); background: none; }
  .slot:hover { border-color: var(--accent); }
  .logo-box { background: repeating-conic-gradient(#333 0 25%, #222 0 50%) 0 0 / 16px 16px; border-radius: 8px; padding: 12px; display: grid; place-items: center; }
  .logo-box img { max-width: 100%; max-height: 90px; }
  .inline { flex-direction: row; gap: 6px; color: var(--text); }
  .preview { background: #222; padding: 16px; border-radius: 8px; text-align: center; font-weight: 900; font-size: 22px;
    text-shadow: 0 0 3px var(--o), 2px 2px 0 var(--o), -2px -2px 0 var(--o), 2px -2px 0 var(--o), -2px 2px 0 var(--o); }
</style>
