(() => {
  const el = id => document.getElementById('sim-' + id);
  const bulbs = [], rows = [];
  let speed = 1;
  let tick = 0, playing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
  let running = false, pending = false;
  async function api(path, data) {
    const result = await dashboardRequest(path, data === undefined ? {} : {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
    });
    if (!result.ok) throw Error('Simulator unavailable or invalid input. Check offline mode and values.');
    return result.json();
  }
  function select(number) {
    el('target').value = String(number);
    rows.forEach((row,i) => row.setAttribute('aria-pressed', String(i+1 === number)));
  }
  function build(zones) {
    for (const zone of zones) {
      const row = document.createElement('button');
      row.title = 'Zone ' + zone.Zone + ' · ' + zone.Name + ' · Bulbs ' + zone.Start + '–' + zone.End;
      row.setAttribute('aria-label', row.title);
      row.textContent = 'Z' + String(zone.Zone).padStart(2,'0');
      const strip = document.createElement('span');
      for (let n = zone.Start; n <= zone.End; n++) {
        const bulb = document.createElement('i');
        bulb.title = 'Bulb ' + n;
        strip.append(bulb);
        bulbs.push(bulb);
      }
      const count = document.createElement('small');
      count.textContent = zone.Count;
      row.append(strip,count);
      row.onclick = () => select(zone.Zone);
      rows.push(row);
      el('map').append(row);
      el('target').add(new Option(zone.Zone + ' · ' + zone.Name, zone.Zone));
    }
    select(0);
  }
  async function draw() {
    if (pending || document.hidden) return;
    pending = true;
    try {
      if (!rows.length) build((await api('zones')).zones);
      const frame = await api('frame?tick=' + Math.floor(tick) + (document.getElementById('cc')?'&catalog=1':''));
      if (frame.bulbs.length !== bulbs.length) throw Error('Unexpected bulb count');
      frame.bulbs.forEach((c,i) => {
        if (bulbs[i].rgb === c) return;
        bulbs[i].rgb = c;
        bulbs[i].style.color = '#' + c.toString(16).padStart(6,'0');
      });
      el('status').textContent = frame.mode + ' · ' + frame.clock.replace('T',' ');
      if (document.activeElement !== el('time') && !el('time').dataset.edited) {
        el('time').value = frame.clock;
      }
      const lib = document.getElementById('library');
      if (lib.dataset.revision && lib.dataset.revision !== frame.libraryRevision && !queuedWrites) {
        document.getElementById('lib-message').textContent =
          'Library changed. Reload this tab before activating presets, editing or using the zone map.';
      }
      running = frame.running;
      labels();
      el('snapshot').textContent = frame.restoreAvailable
        ? 'Original playback saved' : 'No saved playback';
      el('discard').disabled = el('restore').disabled = !frame.restoreAvailable;
      if (trimlightRestoreAvailable !== frame.restoreAvailable) {
        trimlightRestoreAvailable = frame.restoreAvailable;
        trimlightStatusKnown = true;
        trimlightUpdateButtons();
        trimlightPreviewMessage(frame.restoreAvailable
          ? 'Original playback available to restore.' : 'Ready to preview an animation.');
      }
      if (document.activeElement !== el('level')) {
        el('level').value = frame.brightness;
        el('value').textContent = frame.brightness;
      }
      if (document.getElementById('cc')) document.dispatchEvent(new CustomEvent('cc-frame',{detail:frame.bulbs}));
      if (playing) tick += speed;
    } catch (error) {
      el('status').textContent = 'Frame unavailable';
      el('error').textContent = error.message;
    } finally { pending = false; }
  }
  function labels() {
    el('play').textContent = playing ? 'Pause animation' : 'Play animation';
    el('run').textContent = running ? 'Pause clock' : 'Run 1 min/sec';
  }
  async function change(path, data, refresh=true) {
    try {
      await api(path,data);
      if (path === 'clock' || path === 'reset') delete el('time').dataset.edited;
      if (path === 'reset') {
        tick = 0;
        running = false;
        select(0);
        labels();
        refreshSchedules();
        closeScheduleEditor();
      }
      await draw();
      if (refresh) {
        refreshController();
        loadZones();
        trimlightRefreshPreviewStatus();
      }
    } catch (error) {
      el('error').textContent = error.message;
    }
  }
  document.addEventListener('cc-restart',()=>{tick=0; draw();});
  document.addEventListener('cc-speed',e=>{speed=e.detail;});
  el('target').onchange = e => select(Number(e.target.value));
  el('play').onclick = () => { playing = !playing; labels(); };
  el('run').onclick = () => change('clock', {running: !running}, false);
  el('time').oninput = () => el('time').dataset.edited = 'yes';
  el('restore').onclick = () => change('animation-preview/restore', {});
  el('discard').onclick = () => confirm('Discard the original playback backup?') &&
    change('animation-preview/discard', {});
  el('level').oninput = e => el('value').textContent = e.target.value;
  el('level').onchange = e => change('brightness',{value:Number(e.target.value)},false);
  el('set').onclick = () => change('clock',{value:el('time').value},false);
  el('reset').onclick = () => confirm('Reset playback and simulated schedules and discard any playback backup?') && change('reset',{discardBackup:true});
  document.querySelectorAll('#sim [data-mode]').forEach(b =>
    b.onclick = () => change('power',{mode:Number(b.dataset.mode)}));
  document.querySelectorAll('#sim [data-min]').forEach(b =>
    b.onclick = () => change('clock',{advance:Number(b.dataset.min)},false));
  function paint(color) {
    const zone = Number(el('target').value);
    if (zone) return change('paint',{zone,color});
    return change('solid',{color});
  }
  el('apply').onclick = () => paint(el('color').value);
  el('dark').onclick = () => paint('#000000');
  labels();
  setInterval(draw,125);
  draw();
})();
