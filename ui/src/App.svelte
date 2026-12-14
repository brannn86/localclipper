<script>
  import Home from './screens/Home.svelte'
  import Setup from './screens/Setup.svelte'
  import Processing from './screens/Processing.svelte'
  import Review from './screens/Review.svelte'
  import Editor from './screens/Editor.svelte'
  import Kits from './screens/Kits.svelte'
  import Settings from './screens/Settings.svelte'
  import { api, job, preview } from './api.svelte.js'

  const screens = { Home, Setup, Processing, Review, Editor, Kits, Settings }
  const nav = [
    { id: 'Home', label: 'Projects', icon: '▦' },
    { id: 'Kits', label: 'Brand kits', icon: '◆' },
    { id: 'Settings', label: 'Settings', icon: '⚙' },
  ]

  // ctx: { pid, clipId, source } carried between screens
  let screen = $state('Home')
  let ctx = $state({})
  let info = $state(null)

  function go(name, more = {}) {
    screen = name
    ctx = { ...ctx, ...more }
  }

  api('info').then((i) => (info = i))

  const Screen = $derived(screens[screen])
  const section = $derived(['Kits', 'Settings'].includes(screen) ? screen : 'Home')
  const busy = $derived(job.pid && !job.done && !job.error && !job.cancelled)
</script>

<div class="shell">
  <aside>
    <div class="brand"><span class="logo">✂</span> LocalClipper</div>
    <nav>
      {#each nav as n}
        <button class="ghost" class:active={section === n.id} onclick={() => go(n.id)}>
          <span class="icon">{n.icon}</span>{n.label}
        </button>
      {/each}
    </nav>
    <div class="status card">
      {#if info}
        <div class="row small"><span class="dot" class:ok={info.claude} class:bad={!info.claude}></span>{info.claude ? 'Claude CLI found' : 'Claude CLI missing'}</div>
        <div class="row small"><span class="dot ok"></span>{info.device.toUpperCase()} · {info.encoder}</div>
      {:else}
        <div class="row small muted"><span class="dot"></span>Checking hardware…</div>
      {/if}
      {#if busy}
        <button class="ghost small running" onclick={() => go('Processing', { pid: job.pid })}>
          <span class="dot run"></span>{Math.floor(job.pct)}% · {job.label}
        </button>
      {:else}
        <div class="row small muted"><span class="dot"></span>Idle</div>
      {/if}
    </div>
  </aside>

  <main>
    {#if preview.on}<div class="preview-note small">Browser preview with sample data. Run <code>uv run app.py</code> for the real app.</div>{/if}
    {#key screen + (ctx.pid ?? '') + (ctx.clipId ?? '')}
      <Screen {go} {ctx} />
    {/key}
  </main>
</div>

<style>
  .shell { display: grid; grid-template-columns: 220px 1fr; height: 100vh; }
  aside { background: var(--panel); border-right: 1px solid var(--line); padding: 18px 12px; display: flex; flex-direction: column; gap: 20px; }
  .brand { font-weight: 700; font-size: 16px; display: flex; gap: 8px; align-items: center; padding: 0 8px; }
  .logo { background: var(--accent); color: #fff; width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; }
  nav { display: flex; flex-direction: column; gap: 2px; }
  nav button { text-align: left; display: flex; gap: 10px; align-items: center; color: var(--muted); }
  nav button.active { background: var(--panel-2); color: var(--text); }
  .icon { width: 18px; text-align: center; }
  .status { margin-top: auto; padding: 12px; display: flex; flex-direction: column; gap: 6px; background: var(--bg); }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); flex: none; }
  .dot.ok { background: var(--ok); }
  .dot.bad { background: #e5484d; }
  .dot.run { background: var(--accent); animation: pulse 1s infinite alternate; }
  @keyframes pulse { to { opacity: .3; } }
  .running { display: flex; gap: 8px; align-items: center; padding: 0; text-align: left; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  main { overflow: auto; padding: 28px 32px; }
  .preview-note { background: var(--accent-soft); border: 1px solid var(--accent); border-radius: 8px; padding: 6px 12px; margin-bottom: 16px; }
</style>
