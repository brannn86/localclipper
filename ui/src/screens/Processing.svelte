<script>
  import { api, job, resetJob, fmtTime } from '../api.svelte.js'
  let { go, ctx } = $props()

  const steps = [
    { id: 'models', label: 'Downloading models (first run only)' },
    { id: 'download', label: 'Getting the video' },
    { id: 'audio', label: 'Extracting audio' },
    { id: 'tags', label: 'Detecting laughter, applause and music' },
    { id: 'transcribe', label: 'Transcribing' },
    { id: 'pick', label: 'Picking moments with Claude' },
    { id: 'write', label: 'Writing hooks and sound effects with Claude' },
    { id: 'track', label: 'Tracking faces' },
    { id: 'preview', label: 'Making editor previews' },
    { id: 'render', label: 'Rendering clips' },
  ]

  let title = $state('')
  let startError = $state(null)
  // svelte-ignore state_referenced_locally (App remounts screens when ctx changes)
  api('project', ctx.pid).then((p) => (title = p.project.title))

  const mine = $derived(job.pid === ctx.pid)
  const running = $derived(mine && !job.done && !job.error && !job.cancelled)
  const cur = $derived(mine ? steps.findIndex((s) => s.id === job.step) : -1)

  async function resume() {
    startError = null
    resetJob(ctx.pid)
    try { await api('start', ctx.pid) } catch (e) { startError = String(e?.message ?? e); job.pid = null }
  }

  $effect(() => { if (mine && job.done) setTimeout(() => go('Review', { pid: ctx.pid }), 800) })
</script>

<div class="col" style="gap:20px; max-width:800px">
  <div>
    <button class="ghost sm" onclick={() => go('Home')}>← Projects</button>
    <h1>Processing</h1>
    <p class="muted">{title}</p>
  </div>

  {#if !mine}
    <div class="card col">
      <p>This project isn't running. Finished steps are kept, so resuming continues where it stopped.</p>
      {#if startError}<div class="err">{startError}</div>{/if}
      <div class="row"><button class="primary" onclick={resume}>Resume</button><button onclick={() => go('Review', { pid: ctx.pid })}>Open clips</button></div>
    </div>
  {:else}
    <div class="card col" style="gap:14px">
      <div class="spread">
        <div>
          <div class="task">{job.done ? 'Done' : job.label}{job.step_pct != null && running ? ` · ${job.step_pct}%` : ''}</div>
          <div class="muted small">
            {#if job.done}All clips ready{:else if job.cancelled}Cancelled{:else if job.error}Stopped{:else if job.eta != null}~{fmtTime(job.eta)} left{:else}Estimating…{/if}
          </div>
        </div>
        <div class="pct">{Math.floor(job.done ? 100 : job.pct)}%</div>
      </div>
      <div class="bar big" role="progressbar" aria-label="Overall progress" aria-valuenow={Math.floor(job.pct)} aria-valuemin="0" aria-valuemax="100">
        <div class:indet={running && job.step_pct == null} style="width:{job.done ? 100 : job.pct}%"></div>
      </div>
    </div>

    {#if job.error}
      <div class="err">{job.error}</div>
    {/if}

    <div class="card col" style="gap:4px">
      {#each steps as s, i}
        {@const state = job.done || i < cur ? 'done' : i === cur ? (running ? 'active' : 'stopped') : 'wait'}
        <div class="step {state}">
          <span class="ic">{state === 'done' ? '✓' : state === 'active' ? '●' : state === 'stopped' ? '!' : '○'}</span>
          <span class="grow">{i === cur && !job.done ? job.label : s.label}</span>
          {#if state === 'active'}<span class="muted small">{job.step_pct != null ? `${job.step_pct}%` : 'working…'}</span>{/if}
        </div>
      {/each}
    </div>

    <div class="spread">
      {#if running}
        <button onclick={() => api('cancel')}>Cancel</button>
      {:else if job.error || job.cancelled}
        <button class="primary" onclick={resume}>Retry / resume</button>
      {:else}<span></span>{/if}
      <button class="primary" disabled={!job.done} onclick={() => go('Review', { pid: ctx.pid })}>Review clips →</button>
    </div>
  {/if}
</div>

<style>
  .task { font-size: 16px; font-weight: 600; }
  .pct { font-size: 32px; font-weight: 700; color: var(--accent); }
  .bar.big { height: 12px; }
  .indet { animation: pulse .8s infinite alternate; }
  @keyframes pulse { to { opacity: .5; } }
  .step { display: flex; gap: 12px; align-items: center; padding: 8px 4px; color: var(--muted); }
  .step.active { color: var(--text); font-weight: 600; }
  .step.done .ic { color: var(--ok); }
  .step.active .ic { color: var(--accent); }
  .step.stopped .ic { color: #e5484d; }
  .ic { width: 18px; text-align: center; }
</style>
