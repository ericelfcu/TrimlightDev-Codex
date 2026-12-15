// Loaded only by the authenticated offline page. All writes use the existing queue.
(() => {
  if (!isSimulation) throw Error('Simulator required');
  const ui = name => document.getElementById('lib-' + name);
  const element = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  let doc, revision, identities, palette, animations, builtins, source, base, regions;
  const msg = (text, error=false) => {
    ui('message').textContent = text;
    ui('message').dataset.error = error ? 'yes' : 'no';
  };
  async function read(path) {
    const response = await dashboardRequest(path);
    if (!response.ok) throw Error('No saved version available.');
    return response.json();
  }
  async function write(operation, data) {
    // Keep raw JSON tokens for server-side duplicate-key detection. Parse each
    // file first so it cannot inject sibling fields into the request envelope.
    const fields = Object.entries(data).map(([key, value]) => {
      const raw = operation === 'import' || operation === 'house' || operation === 'merge';
      if (raw) {
        try { JSON.parse(value); }
        catch { throw Error('Invalid JSON file. Check syntax and try again.'); }
      }
      return JSON.stringify(key) + ':' + (raw ? value : JSON.stringify(value));
    });
    const body = ['"revision":' + JSON.stringify(revision), ...fields].join(',');
    const payload = '{' + body + '}';
    if (new Blob([payload]).size > 65536) throw Error('Request exceeds 64 KiB. Remove extra JSON formatting.');
    const response=await dashboardRequest('library/' + operation, {method:'POST', body:payload});
    return response.json();
  }
  function action(id, fn) {
    ui(id).onclick = async () => {
      ui('controls').disabled = true;
      try { await fn(); }
      catch (error) {
        msg(error.message, true);
        ui('message').scrollIntoView({block:'center'});
      } finally { ui('controls').disabled = !doc; }
    };
  }
  function field(parent, title, value, type='text') {
    const label = element('label', '', title);
    const control = element(type === 'select' ? 'select' : 'input');
    if (type !== 'select') control.type = type;
    control.value = value;
    label.append(control);
    parent.append(label);
    return control;
  }
  function colors(text) {
    const entries = text.split(',').map(c => c.trim());
    if (entries.length > 30 || entries.some(c => !Object.hasOwn(palette,c) && !/^#[0-9a-f]{6}$/i.test(c)))
      throw Error('Use up to 30 comma-separated named colors or #RRGGBB.');
    return entries;
  }
  function effect(parent, raw) {
    parent.replaceChildren();
    const defaults = {Mode:0, Speed:127, Brightness:255, BulbsPerColor:1};
    const controls = {};
    for (const [key, fallback] of Object.entries(defaults)) {
      const control = field(parent, key === 'BulbsPerColor' ? 'Bulbs per color' : key,
        raw[key] ?? fallback, key === 'Mode' ? 'select' : 'number');
      if (key === 'Mode') {
        for (const item of animations) control.add(new Option(item.name, item.mode));
        control.value = Number(raw[key] ?? fallback);
      } else {
        control.min = key === 'BulbsPerColor' ? 1 : 0;
        control.max = key === 'BulbsPerColor' ? 60 : 255;
        control.required = true;
      }
      controls[key] = control;
    }
    const input = field(parent, 'Colors · ' + Object.keys(palette).join(', ') + ' or #RRGGBB',
      (raw.Colors || ['White']).join(', '));
    input.parentElement.className = 'lib-colors';
    const segments = raw.Segments && field(parent,'Bulbs per color in order · x marks disabled',
      raw.Segments.map(([n,off])=>(off?'x':'')+n).join(', '));
    const dots = element('div');
    input.parentElement.append(dots);
    input.oninput = () => {
      dots.replaceChildren();
      try {
        for (const c of colors(input.value)) {
          const dot = element('i', 'lib-swatch');
          dot.style.backgroundColor = c.startsWith('#') ? c : '#' + palette[c].toString(16).padStart(6,'0');
          dots.append(dot);
        }
      } catch { dots.textContent = 'Check colors'; }
    };
    input.oninput();
    return {
      layout(zoned) {
        input.parentElement.hidden = zoned;
        controls.BulbsPerColor.parentElement.hidden = zoned || !!segments;
        if(segments)segments.parentElement.hidden=zoned;
      },
      values(zoned=false) {
        const result = {...raw};
        for (const [key, control] of Object.entries(controls)) {
          if (zoned && key === 'BulbsPerColor') continue;
          if (!control.checkValidity() || !control.value) throw Error('Invalid ' + key);
          const value = Number(control.value);
          if (value !== Number(raw[key] ?? defaults[key])) result[key] = value;
        }
        if (!zoned) result.Colors = colors(input.value);
        if(segments){
          if(zoned)delete result.Segments;
          else result.Segments=segments.value.split(',').map(s=>{
            const match=/^(x?)([0-9]{1,2})$/.exec(s.trim());
            if(!match)throw Error('Enter counts in color order, e.g. 3, x2, 4.');
            return [Number(match[2]),!!match[1]];
          });
        }
        return result;
      }
    };
  }
  // The server validates the raw maps before sending them. Keep their
  // original spelling for export and use decimal keys in the editor.
  function zoneMap(values = {}) {
    const map = {};
    for (const [key, value] of Object.entries(values)) {
      const n = String(Number(key));
      if (Object.hasOwn(map, n)) throw Error('Duplicate physical zone in preset.');
      map[n] = value;
    }
    return map;
  }
  function section(ranges,settings){
    const row=element('div','lib-zone'),fields=element('div','lib-grid');
    const remove=element('button','','Remove zone effect');
    const editor=effect(fields,settings);
    row.append(element('strong','',ranges.map(([a,b])=>a+'–'+b).join(', ')),fields,remove);
    row.definition=()=>({ranges,effect:editor.values()});
    remove.onclick=()=>{
      if(confirm('Remove this effect from the draft?')){
        row.remove();ui('sections').dispatchEvent(new Event('input',{bubbles:true}));
      }
    };
    ui('sections').append(row);
  }
  function edit(name) {
    source = name;
    const raw = name ? doc.presets[name] : {Type:'Pattern', Colors:['White','Red']};
    ui('list').value = name || '';
    ui('name').value = name || '';
    ui('description').value = raw.Description || '';
    ui('type').value = raw.Type==='Builtin'?'Builtin':raw.Zones?'Zones':'Pattern';
    ui('builtin').value=String(Number(raw.Type==='Builtin'?raw.Mode:0));
    ui('length').value=raw.PixelLen||10;
    ui('reverse').checked=!!raw.Reverse;
    for (const id of ['play','delete','copy']) ui(id).disabled = !source;
    base = effect(ui('base'), raw.Type==='Builtin'?{Mode:0,Speed:raw.Speed,Brightness:raw.Brightness}:raw);
    ui('overrides').replaceChildren();
    const groups=doc.groups||doc.zones.map(z=>({name:z.Name,ranges:[[+z.Start,+z.End]]}));
    ui('section').replaceChildren(...groups.map((g,i)=>new Option(g.name,i)));
    ui('sections').replaceChildren();
    for(const item of raw.Sections||[])section(item.ranges,item.effect);
    ui('add-section').onclick=()=>{
      const g=groups[ui('section').selectedIndex];
      section(g.ranges,{Colors:['Red','Green']});
      ui('sections').dispatchEvent(new Event('input',{bubbles:true}));
    };
    const zoneColors = zoneMap(raw.Zones);
    const zoneEffects = zoneMap(raw.ZoneEffects);
    regions = doc.zones.map(zone => {
      const n = String(Number(zone.Zone));
      const row = element('div','lib-zone');
      row.append(element('strong','', n + ' · ' + zone.Name));
      const color = field(row, 'Base color', zoneColors[n] || 'White');
      const check = field(row,'Override effect', '', 'checkbox');
      check.parentElement.className = 'lib-check';
      const box = element('div', 'lib-grid');
      row.append(box);
      const settings = zoneEffects[n];
      check.checked = !!settings;
      box.hidden = !check.checked;
      let editor;
      check.onchange = () => {
        box.hidden = !check.checked;
        if (check.checked && !editor) editor = effect(box, settings || {Colors:[color.value,'Off']});
      };
      check.onchange();
      ui('overrides').append(row);
      return {n, color, override: () => check.checked ? editor.values() : null};
    });
    ui('type').onchange();
    window.centerEditor?.open(raw);
  }
  ui('type').onchange = () => {
    const zoned = ui('type').value === 'Zones';
    const builtin=ui('type').value==='Builtin';
    ui('builtin-fields').hidden=!builtin;
    ui('base').querySelector('select').parentElement.hidden=builtin;
    ui('overrides').closest('details').hidden=builtin;
    base.layout(zoned||builtin);
    document.querySelectorAll('#cc-motion,#cc-apply-motion,#cc-save-motion,#lib-targets').forEach(item=>{
      (item.id==='lib-targets'?item.closest('details'):item).hidden=builtin;
    });
    for (const row of regions) row.color.parentElement.hidden = !zoned;
  };
  function draft() {
    const zoned = ui('type').value === 'Zones';
    if(ui('type').value==='Builtin'){
      const values=ui('base').querySelectorAll('input[type=number]');
      const builtin={Type:'Builtin',Mode:Number(ui('builtin').value),Speed:values[0].valueAsNumber,
        Brightness:values[1].valueAsNumber,PixelLen:ui('length').valueAsNumber,Reverse:ui('reverse').checked,
        Description:ui('description').value};
      window.centerEditor?.apply(builtin);
      delete builtin.Targets;
      return builtin;
    }
    const preset = base.values(zoned);
    if (zoned !== !!preset.Zones) {
      preset.Type = zoned ? 'Zones' : 'Pattern';
      delete preset.Colors;
      delete preset.Zones;
      if (!zoned) preset.Colors = base.values().Colors;
    }
    if (zoned) {
      const updated = {};
      for (const row of regions) {
        const value = colors(row.color.value);
        if (value.length !== 1) throw Error('Choose one base color for each zone.');
        updated[row.n] = value[0];
      }
      if (JSON.stringify(updated) !== JSON.stringify(zoneMap(preset.Zones))) preset.Zones = updated;
    }
    const sections=Array.from(ui('sections').children,row=>row.definition());
    if(sections.length)preset.Sections=sections;else delete preset.Sections;
    const overrides = {};
    for (const row of regions) {
      const value = row.override();
      if (value) overrides[row.n] = value;
    }
    if (JSON.stringify(overrides) !== JSON.stringify(zoneMap(preset.ZoneEffects))) {
      if (Object.keys(overrides).length) preset.ZoneEffects = overrides;
      else delete preset.ZoneEffects;
    }
    if (ui('description').value || 'Description' in preset) preset.Description = ui('description').value;
    window.centerEditor?.apply(preset);
    return preset;
  }
  function layout() {
    ui('house').replaceChildren();
    const total = Number(doc.zones.at(-1).End);
    const rows = doc.zones.map(z => {
      const row = element('div','lib-row');
      row.append(element('strong','', z.Zone));
      const name = field(row,'Name', z.Name);
      const count = field(row,'Bulbs', z.Count, 'number');
      count.min = 1;
      count.max = total;
      const range = element('output');
      row.append(range);
      ui('house').append(row);
      return {name, count, range};
    });
    function ranges() {
      let end = 0;
      const zones = rows.map(({name,count,range}, i) => {
        const start = end+1;
        end += Number(count.value);
        range.textContent = start + '–' + end;
        return {Zone:i+1, Name:name.value, Start:start, End:end, Count:Number(count.value)};
      });
      ui('total').textContent = end + ' / ' + total + ' bulbs';
      ui('layout').disabled = end !== total || zones.some(z => z.Count < 1 || !Number.isInteger(z.Count));
      return zones;
    }
    ui('house').oninput = ranges;
    ranges();
    action('layout', async () => {
      const affected = Object.keys(doc.presets).filter(n=>doc.presets[n].Zones||doc.presets[n].ZoneEffects);
      if (!confirm('Reassign physical boundaries? This changes every schedule using these designs: '+affected.join(', ')+
        '. Native wiring stays unchanged. Reapproval is required. Cancel to keep the current assignments.')) return;
      await write('zones', {zones:ranges()});
      location.reload();
    });
  }
  async function load(selected) {
    const result = await read('library');
    doc = result.document;
    revision = result.revision;
    identities = result.identities;
    document.getElementById('library').dataset.revision = revision;
    if (result.recovery) {
      msg('Storage recovery required. Only the validated previous version is available. Writes are blocked.', true);
      ui('recover').hidden = false;
      action('recover', async () => {
        if (!confirm('Restore the previous library and restart this dashboard view?')) return;
        await write('recover', {});
        location.reload();
      });
      if(document.getElementById("cc")) location.hash="settings";
      doc = null;
      return;
    }
    palette = result.colors;
    doc.zones.sort((a,b) => Number(a.Zone)-Number(b.Zone));
    const names = Object.keys(doc.presets);
    ui('source').textContent = result.samples ? 'Sample data · import your house below' : 'Local library · ' + names.length + ' presets';
    ui('list').replaceChildren(new Option('New preset',''), ...names.map(n => new Option(n,n)));
    document.querySelectorAll('[data-preset]').forEach(button => {
      const name = button.dataset.preset;
      button.hidden = !names.includes(name);
      button.dataset.revision = revision;
      button.dataset.identity = identities[name] ?? '';
    });
    document.getElementById('edit-christmas-animation').hidden = !names.includes('Christmas');
    if (window.ccLibrary) {
      window.ccLibrary.result = result;
      document.dispatchEvent(new Event('cc-library'));
    }
    edit(names.includes(selected) ? selected : names[0]);
    layout();
    ui('controls').disabled = false;
    msg('Edits stay local. Preview a draft before saving.');
  }
  const canLeave=()=>!window.centerEditor||window.centerEditor.canLeave();
  ui('list').onchange = () => {
    if(canLeave())edit(ui('list').value);
    else ui('list').value=source||'';
  };
  action('new', () => { if(!canLeave())return;edit(''); ui('name').focus(); });
  action('reload', () => location.reload());
  action('play', async () => {
    await dashboardRequest('action',{method:'POST',body:JSON.stringify({command:'preset',name:source,revision,identity:identities[source]})});
    refreshController(); loadZones();
    msg('Playing ' + source);
  });
  action('preview', async () => {
    window.centerEditor?.cancelPreview();
    await write('preview',{preset:draft()});
    await trimlightRefreshPreviewStatus();
    msg('Previewing draft. Restore original playback from the bulb panel.');
    document.getElementById('sim-map').scrollIntoView();
  });
  // Studio variation and motion buttons also bypass the standard action wrapper.
  // Keep the draft still until the new revision is installed. Never retry a stale write.
  async function publishDraft(fn) {
    window.centerEditor?.cancelPreview();
    const controls=ui('controls'), disabled=controls.disabled;
    controls.disabled=true;
    try { return await fn(); }
    finally { controls.disabled=disabled || !doc; }
  }
  async function save(operation, data) {
    if(operation==='edit' && window.centerEditor){
      const previous=doc.presets[data.source];
      const layout=p=>p.Type==='Builtin'?'Builtin':p.Zones?'Zones':'Pattern';
      const change=layout(previous)!==layout(data.preset)?'Replace the layout and settings of ':'Update ';
      if(!confirm(change+data.source+' and its linked schedules? Cancel to save a variation instead.'))return;
    }
    await publishDraft(async()=>{
      await write(operation, data);
      await load(data.name);
      await Promise.all([refreshSchedules(), loadAnimationLibrary()]);
    });
    msg(operation === 'delete' ? 'Deleted. Previous version backed up.' : 'Saved locally. Previous version backed up.');
  }
  action('save', () => save(source ? 'edit' : 'create', {
    ...(source ? {source} : {}), name:ui('name').value.trim(), preset:draft()
  }));
  action('copy', () => {
    if(!canLeave())return;
    const name = prompt('Name for the saved copy', source + ' copy');
    if (name) return save('duplicate',{source,name:name.trim()});
  });
  action('delete', () => {
    if (confirm('Delete “' + source + '” from this simulator?'))
      return save('delete',{name:source,confirm:source});
  });
  async function file(id) {
    const item = ui(id).files[0];
    if (!item || item.size > 65536 || !/\.json$/i.test(item.name)) throw Error('Select a JSON file up to 64 KiB.');
    try { return new TextDecoder('utf-8', {fatal:true}).decode(await item.arrayBuffer()); }
    catch { throw Error('Select a UTF-8 JSON file.'); }
  }
  action('import-house', async () => {
    const zones = await file('zones'), presets = await file('presets');
    if (!confirm('Replace wiring and all incoming names? Check affected schedules and export a backup first.')) return;
    await write('house',{zones,presets});
    location.reload();
  });
  action('import', async () => {
    const document = await file('file');
    if (!confirm('Back up and replace the entire simulator library?')) return;
    await write('import',{document});
    location.reload();
  });
  async function download(backup) {
    const result = await read(backup ? 'library/backup' : 'library');
    const url = URL.createObjectURL(new Blob([JSON.stringify(result.document)], {type:'application/json'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = backup ? 'trimlight-previous.json' : 'trimlight-library.json';
    link.click();
    if (backup) {
      const changes = result.changes;
      msg('Since this backup: ' + changes.added.length + ' added, ' + changes.updated.length +
        ' changed, ' + changes.removed.length + ' removed.');
    }
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  action('export', () => download(false));
  action('backup', () => download(true));
  if (document.getElementById('cc')) {
    window.ccLibrary = {edit, load, save, draft, write, file, msg, get name(){return source;},
      async syncProject(groups,motions){
        await publishDraft(async()=>{
          const saved=await write('project',{groups,motions});
          revision=saved.revision;
          this.result.revision=revision;
          document.querySelectorAll('[data-preset]').forEach(button=>button.dataset.revision=revision);
          Object.assign(doc,{version:2,groups,motions});
          document.getElementById('library').dataset.revision=revision;
          document.dispatchEvent(new Event('cc-library'));
        });
      }
    };
  }
  read('animations').then(catalog => {
    animations = catalog.custom;
    builtins=catalog.builtin;
    ui('builtin').replaceChildren(...builtins.map(a=>new Option(a.name,a.mode)));
    const christmas = document.getElementById('christmas-animation-mode');
    for (const mode of animations) {
      if (![...christmas.options].some(o => Number(o.value) === mode.mode)) {
        christmas.add(new Option(mode.name, mode.mode));
      }
    }
    return load();
  }).catch(error => msg(error.message, true));
})();
