<script>
  // Instructions for Claude + preset picker + model choice. Used by Setup and Review (re-pick).
  import { api } from './api.svelte.js'
  let { guide = $bindable(''), model = $bindable('sonnet') } = $props()

  const modelInfo = {
    sonnet: 'Sonnet — balanced (default)',
    opus: 'Opus — best judgment, uses more of your Pro limit',
    haiku: 'Haiku — fastest, lightest on your limit',
  }

  let presets = $state([])
  let models = $state(['sonnet'])
  let naming = $state(false)
  let name = $state('')
  let error = $state(null)

  const load = () => api('presets').then((p) => (presets = p))
  load()
  api('claude_models').then((m) => (models = m))

  // Which preset the text currently matches (if any)
  const current = $derived(presets.find((p) => p.text === guide.trim()))

  function choose(e) {
    const p = presets.find((x) => x.name === e.target.value)
    if (p) guide = p.text
  }

  async function save() {
    error = null
    try {
      await api('save_preset', name, guide)
      naming = false
      name = ''
      await load()
    } catch (e) { error = String(e?.message ?? e) }
  }

  async function remove() {
    if (!current || current.builtin || !confirm(`Delete preset "${current.name}"?`)) return
    await api('delete_preset', current.name)
    await load()
  }
</script>

<div class="col">
  <div class="row">
    <label class="grow">Preset
      <select value={current?.name ?? ''} onchange={choose}>
        <option value="">{guide.trim() ? 'Custom instructions' : 'None: Claude picks the best moments'}</option>
        {#each presets as p}<option value={p.name}>{p.name}{p.builtin ? '' : ' (mine)'}</option>{/each}
      </select>
    </label>
    <label class="grow">Claude model
      <select bind:value={model}>
        {#each models as m}<option value={m}>{modelInfo[m] ?? m}</option>{/each}
      </select>
    </label>
  </div>

  <label>Instructions for Claude (optional)
    <textarea rows="3" bind:value={guide}
      placeholder="e.g. Focus on the business advice, skip the jokes. Every clip must include the guest talking."></textarea>
  </label>

  <div class="row small">
    {#if naming}
      <input placeholder="Preset name" bind:value={name} aria-label="Preset name"
        onkeydown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') naming = false }} />
      <button class="sm primary" disabled={!name.trim()} onclick={save}>Save</button>
      <button class="sm ghost" onclick={() => (naming = false)}>Cancel</button>
    {:else}
      <button class="sm" disabled={!guide.trim() || current} onclick={() => (naming = true)}>Save as preset</button>
      {#if current && !current.builtin}<button class="sm" onclick={remove}>Delete preset</button>{/if}
      <span class="muted">Your instructions come first; clip length and no-overlap rules still apply.</span>
    {/if}
  </div>
  {#if error}<div class="err small">{error}</div>{/if}
</div>
