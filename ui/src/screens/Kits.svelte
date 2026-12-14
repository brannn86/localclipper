<script>
  import { kits, safeZones } from '../mock.js'
  let sel = $state('k1')
  const kit = $derived(kits.find((k) => k.id === sel))
</script>

<div class="col" style="gap:20px">
  <div class="spread">
    <div><h1>Brand kits</h1><p class="muted">Logo, fonts, colors, intro/outro and assets applied to every clip.</p></div>
    <div class="row"><button>Import .zip</button><button class="primary">+ New kit</button></div>
  </div>

  <div class="layout">
    <div class="col" style="gap:8px">
      {#each kits as k}
        <button class="kit" class:on={sel === k.id} onclick={() => (sel = k.id)}>
          <span class="sw" style="background:{k.color}"></span>
          <div class="grow"><b>{k.name}</b><div class="muted small">{k.assets} assets</div></div>
        </button>
      {/each}
    </div>

    {#key sel}
      <div class="col">
        <div class="card col">
          <div class="spread"><h2>{kit.name}</h2><div class="row"><button class="sm">Duplicate</button><button class="sm">Export .zip</button><button class="sm">Delete</button></div></div>
          <label>Name<input value={kit.name} /></label>
        </div>

        <div class="two">
          <div class="card col">
            <h3>Logo</h3>
            <div class="slot">{kit.logo ?? 'Drop logo (PNG with transparency)'}</div>
            <label>Position<select><option>Top right</option><option>Top left</option><option>Bottom right</option><option>Bottom left</option></select></label>
            <label>Size<input type="range" min="5" max="30" value="12" /></label>
            <label>Opacity<input type="range" min="10" max="100" value="90" /></label>
          </div>

          <div class="card col">
            <h3>Subtitles</h3>
            <label>Font<select><option>{kit.font}</option><option>+ Add font file (.ttf/.otf)</option></select></label>
            <div class="row">
              <label class="grow">Text<input type="color" value="#ffffff" /></label>
              <label class="grow">Highlight<input type="color" value={kit.color} /></label>
              <label class="grow">Outline<input type="color" value="#000000" /></label>
            </div>
            <div class="preview" style="font-family:{kit.font}">KOPI KITA <span style="color:{kit.color}">ENAK</span> BANGET</div>
          </div>

          <div class="card col">
            <h3>Intro / Outro</h3>
            <div class="slot">{kit.intro ?? 'Drop intro video'}</div>
            <div class="slot">{kit.outro ?? 'Drop outro video'}</div>
            <label class="row inline"><input type="checkbox" checked /> Crossfade (0.3s)</label>
          </div>

          <div class="card col">
            <h3>Extra assets</h3>
            <div class="assets">
              {#each Array(kit.assets) as _, i}<div class="thumb a">asset {i + 1}</div>{/each}
              <div class="slot a">+ Add</div>
            </div>
            <p class="muted small">Overlays, lower thirds, background music, sound effects.</p>
          </div>

          <div class="card col" style="grid-column: span 2">
            <h3>Safe zones (%)</h3>
            <div class="zones">
              {#each Object.entries(safeZones) as [p, z]}
                <div class="col" style="gap:6px">
                  <b>{p}</b>
                  {#each Object.entries(z) as [side, v]}
                    <label class="row inline zl">{side}<input type="number" value={v} style="width:70px" /></label>
                  {/each}
                </div>
              {/each}
            </div>
          </div>
        </div>
      </div>
    {/key}
  </div>
</div>

<style>
  .layout { display: grid; grid-template-columns: 240px 1fr; gap: 16px; align-items: start; }
  .kit { display: flex; gap: 10px; align-items: center; text-align: left; padding: 12px; }
  .kit.on { border-color: var(--accent); background: var(--accent-soft); }
  .sw { width: 26px; height: 26px; border-radius: 6px; border: 1px solid var(--line); flex: none; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  .slot { border: 2px dashed var(--line); border-radius: 8px; padding: 16px; text-align: center; color: var(--muted); cursor: pointer; }
  .slot:hover { border-color: var(--accent); }
  .inline { flex-direction: row; gap: 6px; color: var(--text); }
  .preview { background: #222; padding: 16px; border-radius: 8px; text-align: center; font-weight: 900; font-size: 20px; text-shadow: 2px 2px 0 #000; }
  .assets { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .a { aspect-ratio: 1; display: grid; place-items: center; padding: 0; font-size: 12px; }
  .zones { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
  .zl { justify-content: space-between; text-transform: capitalize; }
</style>
