(() => {
  'use strict';
  const $ = id=>document.getElementById(id);
  const cc = id=>$('cc-'+id);
  const lib = window.ccLibrary;
  const node = (type, text='')=>{const e=document.createElement(type);e.textContent=text;return e;};
  const notice = text=>{cc('notice').textContent=text;if(text) cc('notice').scrollIntoView({block:'nearest'});};
  const run = fn=>async(...args)=>{try {await fn(...args);} catch(e){notice(e.message);}};
  function button(label, handler, cls='') {
    const b=node('button',label);b.className=cls;b.onclick=run(handler);return b;
  }
  const row=()=>{const d=node('div');d.className='cc-row';return d;};
  const clone = value=>JSON.parse(JSON.stringify(value));
  const edge=$('edge'), studio=$('library'), photo=cc('photo');
  let model, doc, groups=[], motions={}, actual, page, dirty=false, editing=false;
  let previewTimer, photos, undo=[], selected=new Set();
  document.title='Trimlight Control Center';
  const cards=[...document.querySelectorAll('body > .card')].filter(e=>e!==studio);
  const [controller,shortcuts,catalog,zoneTools,timers,summary]=cards;
  cc('sim-status').append(controller,summary);
  cc('shortcuts').append(shortcuts);
  cc('catalog').append(catalog);
  cc('zone-tools').append(zoneTools);
  cc('timers').append(timers);
  document.querySelectorAll('body > h1, body > .subtitle').forEach(e=>e.hidden=true);
  $('toggle-zones').textContent='Show all zones';
  zoneTools.querySelector('.subtitle').textContent='Preview controls only. Use the live panel for physical changes.';
  const [effects,wiring,files]=studio.querySelectorAll('details');
  const controls=$('lib-controls');
  const weekly=$('edge-schedule')?.closest('details'), liveZones=$('edge-zones')?.closest('details');
  if(edge) {
    edge.querySelector('small').textContent='PHYSICAL LIGHTS';
    edge.querySelector('a').href='#studio';
  }
  const nav=[...document.querySelectorAll('#cc nav a[href^="#"]')];
  function route() {
    clearTimeout(previewTimer);
    const alias={'#library':'designs','#sim-map':'preview'};
    const key=alias[location.hash] || location.hash.slice(1);
    const link=nav.find(a=>a.hash==='#'+key)||nav[0];
    page=link.hash.slice(1);
    nav.forEach(a=>{
      $(a.hash.slice(1)).hidden=a!==link;
      if(a===link) a.setAttribute('aria-current','page'); else a.removeAttribute('aria-current');
    });
    cc('title').textContent=link.textContent;
    $('cc').dataset.view=page;
    notice('');
    const place=(e,parent,visible)=>{if(!e)return; parent.append(e);e.hidden=!visible;};
    const sim=page==='studio' ? $('studio') : cc('simulator');
    place($('sim-tag'),sim,true);place($('sim'),sim,true);
    const libraryPage=page==='settings'||page==='zones';
    place(studio,libraryPage?(page==='settings'?cc('files'):$('zones')):cc('studio'),true);
    for(const child of controls.children) child.hidden=libraryPage;
    wiring.hidden=page!=='zones';files.hidden=page!=='settings';
    files.open=page==='settings';
    if(!libraryPage){
      $('lib-builtin-fields').hidden=$('lib-type').value!=='Builtin';
      effects.hidden=!$('lib-builtin-fields').hidden;
    }
    $('lib-title').textContent=page==='settings'?'Backups and imports':page==='zones'?'Physical wiring':'Preset & animation studio';
    if(edge) {
      place(edge,page==='plans'?cc('weekly'):page==='zones'?cc('physical'):cc('live'),true);
      weekly.hidden=page!=='plans';weekly.open=!weekly.hidden;
      liveZones.hidden=page!=='zones';liveZones.open=!liveZones.hidden;
      $('edge-controls').hidden=page==='plans';
      for(const child of $('edge-controls').children) {
        if(child!==liveZones)child.hidden=page==='zones';
      }
    }
    place(photo,page==='zones'?cc('mapping'):sim,['preview','studio','zones'].includes(page));
    cc('photo-edit').hidden=page!=='zones';
    window.scrollTo(0,0);
    link.scrollIntoView({inline:'nearest',block:'nearest'});
  }
  function go(key){
    if(location.hash!=='#'+key)history.pushState(null,'','#'+key);
    route();
  }
  window.addEventListener('hashchange',route);
  const tools=$('sim-play').parentElement;
  const rate=node('select');rate.setAttribute('aria-label','Preview speed');
  for(const n of [0.25,0.5,1,2,4])rate.add(new Option(n+'×',n));
  rate.value='1';
  rate.onchange=()=>document.dispatchEvent(new CustomEvent('cc-speed',{detail:Number(rate.value)}));
  tools.append(button('Restart',()=>document.dispatchEvent(new Event('cc-restart'))),rate);
  cc('to-map').onclick=()=>photo.scrollIntoView({block:'start'});
  tools.append(button('House view ↓',()=>photo.scrollIntoView({block:'start'})));
  const photoTools=cc('photo-tools');
  const toggle=button('Play animation',()=>$('sim-play').click());
  const brightness=node('input');brightness.type='range';brightness.min=0;brightness.max=255;
  const level=node('label','Preview brightness ');level.append(brightness);
  brightness.onchange=()=>{
    $('sim-level').value=brightness.value;
    $('sim-level').dispatchEvent(new Event('change'));
  };
  const photoRate=rate.cloneNode(true);photoRate.value=rate.value;
  photoRate.onchange=()=>{rate.value=photoRate.value;rate.onchange();};
  document.addEventListener('cc-frame',()=>{
    toggle.textContent=$('sim-play').textContent;
    if(document.activeElement!==brightness)brightness.value=$('sim-level').value;
    photoRate.value=rate.value;
  });
  photoTools.append(toggle,photoRate,level,button('LED strips',()=>{go('preview');$('sim').scrollIntoView();}));
  const extra=node('div');extra.className='cc-extra';
  extra.innerHTML=`<div class="lib-grid"><label>Category<input id="cc-category" maxlength="64"></label>
    <label>Tags (comma separated)<input id="cc-tags"></label><label>Favorite<input id="cc-star" type="checkbox"></label></div>
    <div class="cc-row"><select id="cc-motion" aria-label="Reusable animation"></select>
    <button id="cc-apply-motion">Use animation</button><button id="cc-save-motion">Save animation</button></div>
    <details><summary>Target logical zones</summary><p>Unselected bulbs turn off. Partial animated designs are preview only.</p>
    <div id="lib-targets"></div><output id="cc-fixed"></output><button id="cc-whole">Whole house</button></details>`;
  $('lib-base').after(extra);
  const variation=button('Save variation',async()=>{
    const name=prompt('New preset name');
    if(name)await lib.save('create',{name:name.trim(),preset:lib.draft()});
  });
  $('lib-save').after(variation);
  let pinned;
  const rangesText = ranges=>ranges.map(([a,b])=>a+'-'+b).join(', ');
  function targets(ranges) {
    pinned=ranges;
    cc('fixed').textContent=ranges?'Fixed bulbs: '+rangesText(ranges):'Whole house';
    const inputs=$('lib-targets').querySelectorAll('input');
    inputs.forEach((input,i)=>input.checked=!!ranges && savedGroups()[i].ranges.every(([a,b])=>
      ranges.some(([l,r])=>l<=a&&b<=r)));
  }
  function savedGroups(){
    return doc.groups || doc.zones.map(z=>({name:z.Name,description:'',ranges:[[+z.Start,+z.End]],points:[]}));
  }
  function changed(){
    if(page!=='studio') return;
    editing=true;lib.msg('Unsaved edits · preview only');
    clearTimeout(previewTimer);
    previewTimer=setTimeout(run(async()=>{
      if(page!=='studio'||!editing||controls.disabled)return;
      await lib.write('preview',{preset:lib.draft()});
      lib.msg('Draft preview · unsaved');
    }),350);
  }
  window.centerEditor={
    get unsaved(){return editing;},
    cancelPreview(){clearTimeout(previewTimer);},
    canLeave:()=>!editing||confirm('Leave the unsaved Studio draft?'),
    open(raw){
      clearTimeout(previewTimer);editing=false;
      cc('category').value=raw.Category||'';
      cc('tags').value=(raw.Tags||[]).join(', ');
      cc('star').checked=!!raw.Favorite;
      $('lib-targets').replaceChildren();
      savedGroups().forEach(group=>{
        const label=node('label',group.name), input=node('input');input.type='checkbox';
        input.onchange=()=>{
          const rows=savedGroups().filter((_,i)=>$('lib-targets').querySelectorAll('input')[i].checked);
          if(pinned&&!confirm('Replace fixed bulb ranges '+rangesText(pinned)+' with '+
            (rows.length?rangesText(rows.flatMap(g=>g.ranges)):'the whole house')+'?')){
            targets(pinned);return;
          }
          targets(rows.length?rows.flatMap(g=>g.ranges):undefined);
          changed();
        };
        label.prepend(input);$('lib-targets').append(label);
      });
      targets(raw.Targets);
    },
    apply(raw){
      for(const k of ['Category','Tags','Favorite','Targets'])delete raw[k];
      if(cc('category').value.trim()) raw.Category=cc('category').value.trim();
      if(cc('tags').value.trim()) raw.Tags=cc('tags').value.split(',').map(v=>v.trim());
      if(cc('star').checked)raw.Favorite=true;
      if(pinned)raw.Targets=pinned;
    }
  };
  cc('whole').onclick=()=>{if(!pinned||confirm('Remove fixed ranges and light the whole house?')){targets();changed();}};
  controls.addEventListener('input',e=>{
    if(e.target!==$('lib-list') && !files.contains(e.target) && !wiring.contains(e.target) && e.target!==cc('motion') && e.target!==$('lib-section') && !$('lib-targets').contains(e.target)) changed();
  });
  const baseFields=()=>$('lib-base').querySelectorAll('select,input');
  cc('apply-motion').onclick=()=>{
    const m=motions[cc('motion').value]; if(!m)return;
    const [mode,speed]=baseFields(); mode.value=Number(m.Mode);speed.value=m.Speed;changed();
  };
  cc('save-motion').onclick=run(async()=>{
    const name=prompt('Name for this reusable mode and speed');
    if(!name)return;
    if(Object.hasOwn(motions,name))throw Error('Animation name already used.');
    if(!baseFields()[1].checkValidity())throw Error('Check speed.');
    const [mode,speed]=baseFields();
    const next={...motions,[name]:{Mode:+mode.value,Speed:+speed.value}};
    // Keep the unsaved draft open. Advance only to the revision just written.
    await lib.syncProject(savedGroups(),next);
    notice('Animation saved. Save the draft separately.');
  });
  function openEditor(name) {
    if(editing&&!confirm('Leave the unsaved draft?'))return false;
    if(!model||controls.disabled)throw Error('Wait for the library or recover it in Settings.');
    go('studio');lib.edit(name);return true;
  }
  cc('new').onclick=run(()=>openEditor(''));
  function card(name){
    const p=doc.presets[name], art=node('article'), bar=node('div'), buttons=row();
    let colors=p.Zones?Object.entries(p.Zones).sort(([a],[b])=>a-b).map(([,v])=>v):p.Colors||[];
    if(p.Segments){
      colors=colors.flatMap((color,i)=>Array(p.Segments[i][0]).fill(p.Segments[i][1]?'Off':color));
    }
    bar.className='strand';
    for(let i=0;colors.length&&i<24;i++){
      const color=colors[Math.floor(i/(p.Zones?1:Number(p.BulbsPerColor||1)))%colors.length];
      const bulb=node('i');
      bulb.style.color=color.startsWith('#')?color:'#'+model.colors[color].toString(16).padStart(6,'0');
      bar.append(bulb);
    }
    const id=model.identities[name], rev=model.revision;
    if(!colors.length)bar.textContent='Built-in animation · '+p.Mode;
    art.append(node('small','Local'),bar,node('strong',(p.Favorite?'★ ':'')+name),
      node('small',[p.Category,...(p.Tags||[]),animated(p)?'Animated':'Static'].filter(Boolean).join(' · ')));
    if(model.limits?.[name]) art.append(node('p',model.limits[name]));
    buttons.append(button('Edit',()=>openEditor(name)),button('Preview',()=>{
      if(openEditor(name)){$('lib-play').click();go('preview');}
    },'go'));
    if(!edge||!actual)buttons.append(button('Test schedule',()=>{
      go('plans');testWindow(id);cc('test-week').scrollIntoView();
    }));
    if(edge&&actual&&!model.limits?.[name]){
      for(const schedule of [false,true]){
        const action=button(schedule?'Schedule':'Activate',()=>{
        go(schedule?'plans':'home');
        if(!actual||actual.revision!==rev)return notice('Connect and review the latest library first.');
        window.ccPhysical(id,rev,schedule);
        },schedule?'':'physical');
        action.disabled=!actual.matched||actual.armed||actual.revision!==rev||(!schedule&&actual.backup&&!actual.canRestore);
        buttons.append(action);
      }
    }
    art.append(buttons);return art;
  }
  const animated=p=>p.Type==='Builtin'||Number(p.Mode||0)>0||Object.values(p.ZoneEffects||{}).some(e=>Number(e.Mode||0)>0)||(p.Sections||[]).some(s=>Number(s.effect.Mode||0)>0);
  function nativeCard(item,review){
    const art=node('article'), actions=row();
    if(!item.reference)art.dataset.nativeId=item.id;
    art.append(node('small','Controller · '+(item.id===null?'no ID':'#'+item.id)),node('strong',item.name));
    if(item.playable){
      const activate=button('Activate',()=>{
        if(actual!==review)throw Error('Review this controller again.');
        go('home');window.ccNative(item,review);
      },'physical');
      activate.disabled=!review.matched||review.armed||(review.backup&&!review.canRestore);
      actions.append(activate);
    }
    if(item.local){
      actions.append(button('Save as Local Preset',async()=>{
        if(editing)throw Error('Save your Studio draft first.');
        if(actual!==review||model.revision!==review.revision)throw Error('Review the current library first.');
        const name=prompt('Name this independent local copy. The controller original stays unchanged.',
          Object.hasOwn(doc.presets,item.name)?item.name+' copy':item.name)?.trim();
        if(!name)return;
        await lib.save('create',{name,preset:item.local});
        go('studio');notice('Saved locally. Review current state before physical use.');
      }));
    }else art.append(node('p',item.playable?
      'Additional controller settings cannot be copied exactly. Activation only.':
      'Incomplete or unsupported definition. '+(item.reason||'')+'. Safe activation and local copying are unavailable.'));
    art.append(actions);
    return art;
  }
  function listing(){
    if(!doc)return;
    const term=cc('search').value.trim().toLowerCase(), filter=cc('filter').value;
    const names=Object.keys(doc.presets);
    const source=cc('source').value,category=cc('category-filter').value;
    const matches=names.filter(name=>{
      if(source==='Controller'||category&&doc.presets[name].Category!==category)return false;
      const p=doc.presets[name];
      return [name,p.Category,p.Description,...(p.Tags||[])].join(' ').toLowerCase().includes(term) &&
        (filter==='All'||(filter==='Favorites'?p.Favorite:animated(p)===(filter==='Animated')));
    });
    const native=actual?[...actual.native,...actual.references]:[];
    cc('review').hidden=!actual;
    const remote=native.filter(item=>source!=="Local"&&!category&&(item.name+' #'+item.id).toLowerCase().includes(term)&&
      (filter==='All'||(item.local&&filter!=='Favorites'&&animated(item.local)===(filter==='Animated'))));
    cc('sources').textContent=(matches.length+remote.length)+' shown · '+names.length+' local · '+(actual?
      (actual.reported??'Unknown')+' controller reported · '+actual.native.length+' valid IDs · '+actual.references.length+' reference only':
      edge?'Connect and review to include controller presets.':'Offline preview');
    const entries=[...matches.map(name=>({name,element:card(name)})),
      ...remote.map(item=>({name:item.name,element:nativeCard(item,actual)}))];
    const order=cc('sort').value;
    if(order!=='source')entries.sort((a,b)=>(order==='asc'?1:-1)*a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:'base'}));
    cc('cards').replaceChildren(...entries.map(entry=>entry.element));
    if(actual&&actual.revision!==model.revision)cc('sources').textContent+=' · Review controller to use the latest library.';
    if(!matches.length&&!remote.length)cc('cards').append(node('p','No presets match this filter.'));
    const favorites=names.filter(n=>doc.presets[n].Favorite);
    cc('favorites').replaceChildren(...favorites.map(card));
    cc('quick-title').textContent=favorites.length?'Favorites':'Try a preset';
    if(!favorites.length)cc('favorites').append(...names.slice(0,3).map(card));
    cc('hint').textContent=(model.samples?'Sample library · check your installation before live use. ':'')+
      (favorites.length?'':names.length?'Mark favorites in the Studio to pin them here.':'Open the library to create your first preset.');
  }
  cc('review').onclick=()=>{$('edge-refresh').click();};
  cc('sort').onchange=cc('source').onchange=cc('category-filter').onchange=cc('filter').onchange=cc('search').oninput=listing;
  // Logical coverage is a partition. Presets store the intervals, never indices.
  const total=()=>Number(doc.zones.at(-1).End);
  const flatten=g=>g.ranges.flatMap(([a,b])=>Array.from({length:b-a+1},(_,j)=>a+j)).sort((a,b)=>a-b);
  function parseRanges(text){
    return text.split(',').map(part=>{
      const m=/^(\d{1,4})(?:\s*-\s*(\d{1,4}))?$/.exec(part.trim());
      if(!m||+m[1]<1||+(m[2]||m[1])>total()||+m[1]>+(m[2]||m[1]))throw Error('Use inclusive ranges from 1 to '+total()+'.');
      return [+m[1],+(m[2]||m[1])];
    });
  }
  function coverage(){
    const used=new Set();
    const names=new Set();
    for(const g of groups){
      if(!g.ranges.length)throw Error('Add a bulb range to '+g.name+'.');
      if(!g.name.trim()||names.has(g.name.trim().toLowerCase()))throw Error('Use distinct names.');
      names.add(g.name.trim().toLowerCase());
      for(const n of flatten(g)){
        if(used.has(n))throw Error('Bulb '+n+' is assigned twice.');
        used.add(n);
      }
    }
    if(used.size!==total()){
      const missing=Array.from({length:total()},(_,i)=>i+1).filter(n=>!used.has(n));
      throw Error(missing.length+' bulbs uncovered. Check '+missing.slice(0,10).join(', ')+(missing.length>10?'…':'.'));
    }
    const previous=savedGroups();
    const changed=new Set();
    groups.forEach((g,i)=>{
      if(JSON.stringify(g.ranges)!==JSON.stringify(previous[i]?.ranges)){
        for(const n of flatten(g))changed.add(n);
      }
    });
    const affected=Object.keys(doc.presets).filter(n=>{
      const p=doc.presets[n];
      return changed.size&&(!p.Targets||flatten({ranges:p.Targets}).some(b=>changed.has(b)));
    });
    const ids=new Set(affected.map(n=>model.identities[n]));
    const rules=actual?.plan.rules.filter(rule=>ids.has(rule.identity)).length;
    return used.size+' bulbs covered. '+(rules?rules+' linked weekly rules on the reviewed controller. ':'')+(affected.length?'Review '+affected.join(', ')+
      '. Their scenes, animations and scheduled playback keep the original bulb numbers. Reopen a preset to retarget it.':'No design needs remapping.');
  }
  function checkMap(){
    try{
      if(cc('groups').querySelector('[aria-invalid=true]'))throw Error('Correct the highlighted ranges.');
      cc('impact').textContent=coverage();cc('save-map').disabled=false;
    }catch(e){cc('impact').textContent=e.message;cc('save-map').disabled=true;}
    cc('map-export').disabled=cc('save-map').disabled;
    cc('undo').disabled=!undo.length;
    cc('merge').disabled=selected.size<2;
    cc('use').disabled=!selected.size||dirty||cc('save-map').disabled;
    cc('revert').disabled=!dirty;
  }
  function remember(){
    undo.push(clone(groups));if(undo.length>40)undo.shift();dirty=true;
  }
  function mutate(fn){
    if(cc('groups').querySelector('[aria-invalid=true]'))throw Error('Correct the range before continuing.');
    remember();fn();selected.clear();renderMap();
  }
  function renderMap(){
    cc('groups').replaceChildren();cc('bands').replaceChildren();
    const current=cc('path').selectedIndex;
    cc('path').replaceChildren(...groups.map((g,i)=>new Option(g.name,i)));
    cc('path').selectedIndex=Math.max(0,Math.min(current,groups.length-1));
    groups.forEach((g,i)=>{
      const band=node('i');band.style.flex=String(flatten(g).length);
      band.style.backgroundColor='hsl('+((i*47+168)%360)+' 70% 62%)';
      band.title=g.name;cc('bands').append(band);
      const r=node('div'), choose=node('input');choose.type='checkbox';
      choose.setAttribute('aria-label','Select '+g.name);choose.checked=selected.has(i);
      choose.onchange=()=>{if(choose.checked)selected.add(i);else selected.delete(i);checkMap();};r.append(choose);
      for(const [name,key] of [['Zone','name'],['Description','description'],['Bulb ranges','ranges']]){
        const label=node('label',name), input=node('input');
        input.value=key==='ranges'?rangesText(g.ranges):g[key];
        input.maxLength=key==='name'?64:key==='description'?512:12000;
        let saved=false;
        input.oninput=()=>{
          if(!saved){remember();saved=true;}
          try{
            g[key]=key==='ranges'?parseRanges(input.value):input.value;
            if(key==='name')cc('path').options[i].text=g.name;
            if(key==='ranges'){
              band.style.flex=String(flatten(g).length);count.textContent=flatten(g).length+' bulbs';
            }
            input.removeAttribute('aria-invalid');
          }catch{input.setAttribute('aria-invalid','true');}
          checkMap();
        };
        label.append(input);r.append(label);
      }
      const actions=row(),count=node('small',flatten(g).length+' bulbs');
      actions.append(count,button('Split',()=>{
        const bulbs=flatten(g);
        const n=prompt('First bulb of the new zone',bulbs[Math.floor(bulbs.length/2)]);
        if(n===null)return;
        if(!bulbs.includes(+n)||+n===bulbs[0])throw Error('Choose a bulb after the first in this zone.');
        mutate(()=>{
          const left=[],right=[];
          for(const [a,b] of g.ranges){
            if(a<+n)left.push([a,Math.min(+n-1,b)]);
            if(b>=+n)right.push([Math.max(a,+n),b]);
          }
          g.ranges=left;
          groups.splice(i+1,0,{name:g.name+' B',description:g.description,ranges:right,points:[]});
        });
      }),button('↑',()=>i>0&&mutate(()=>groups.splice(i-1,0,...groups.splice(i,1)))),
      button('↓',()=>i<groups.length-1&&mutate(()=>groups.splice(i+1,0,...groups.splice(i,1)))),
      button('Delete',()=>confirm('Remove '+g.name+'? Reassign its bulbs before saving.')&&mutate(()=>groups.splice(i,1))));
      const [split,up,down]=actions.querySelectorAll('button');
      up.setAttribute('aria-label','Move '+g.name+' up');down.setAttribute('aria-label','Move '+g.name+' down');
      up.disabled=i===0;down.disabled=i===groups.length-1;
      r.append(actions);cc('groups').append(r);
    });
    checkMap();drawPhoto();
  }
  cc('add').onclick=run(()=>mutate(()=>groups.push({name:'Zone '+(groups.length+1),description:'',ranges:[],points:[]})));
  cc('merge').onclick=run(()=>{
    const picks=groups.filter((_,i)=>selected.has(i));
    if(picks.length<2)throw Error('Choose at least two zones.');
    if(confirm('Merge into '+picks[0].name+'? Existing photo paths retain their physical bulbs.'))mutate(()=>{
      picks[0].ranges=picks.flatMap(g=>g.ranges).sort((a,b)=>a[0]-b[0]);
      picks[0].points=[];
      groups=groups.filter(g=>!picks.slice(1).includes(g));
    });
  });
  cc('undo').onclick=()=>{if(undo.length){groups=undo.pop();dirty=JSON.stringify(groups)!==JSON.stringify(savedGroups());selected.clear();renderMap();}};
  cc('revert').onclick=()=>{if(confirm('Reset map to saved version?')){dirty=false;undo=[];selected.clear();groups=clone(savedGroups());renderMap();}};
  cc('use').onclick=run(()=>{
    coverage();
    if(!selected.size||dirty)throw Error('Save the map and select zones first.');
    const ranges=groups.filter((_,i)=>selected.has(i)).flatMap(g=>g.ranges);
    if(openEditor('')){targets(ranges);extra.querySelector('details').open=true;changed();}
  });
  cc('save-map').onclick=run(async()=>{
    if(editing)throw Error('Save the Studio draft first.');
    if(confirm(coverage()+' Save this logical map without changing any design?')){
      await photos.archive();
      // The detached migration is authoritative after a boundary change.
      const originals=savedGroups().filter(g=>g.points.length);
      const updated=groups.map(g=>originals.some(o=>JSON.stringify(o.points)===JSON.stringify(g.points)&&
        JSON.stringify(flatten(o))!==JSON.stringify(flatten(g)))?{...g,points:[]}:g);
      await lib.write('project',{groups:updated,motions});dirty=false;undo=[];selected.clear();
      await lib.load(lib.name);notice('Zone map saved. Playback and wiring unchanged.');
    }
  });
  cc('map-export').onclick=run(()=>{
    coverage();
    const link=node('a');link.download='trimlight-zones.json';
    link.href=URL.createObjectURL(new Blob([JSON.stringify({version:1,bulbs:total(),groups})],{type:'application/json'}));
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000);
  });
  cc('map-import').onchange=run(async()=>{
    const file=cc('map-import').files[0];
    if(!file||file.size>65536)throw Error('Select a zone map up to 64 KiB.');
    const result=await dashboardRequest('map/validate',{method:'POST',body:await file.text()});
    const data=await result.json();mutate(()=>groups=data.groups);
  });
  function drawPhoto(){photos?.draw();}
  // Both editors use the pure weekly calculation. Only the live editor can save.
  const windows=cc('windows'),agenda=cc('agenda');
  let forecastVersion=0;
  function invalidate(){
    ++forecastVersion;agenda.replaceChildren();cc('week-result').textContent='';
  }
  document.addEventListener('cc-plan-edited',invalidate);
  cc('test-week').oninput=invalidate;
  cc('date').valueAsDate=new Date();
  function testWindow(identity){
    if(windows.children.length>=32)throw Error('Use up to 32 windows.');
    const line=row(),selection=node('select');
    selection.setAttribute('aria-label','Test preset');
    for(const [name,id] of Object.entries(model.identities))selection.add(new Option(name,id));
    if(identity)selection.value=identity;
    function field(text,type,value){
      const label=node('label',text),input=node('input');input.type=type;
      if(type==='checkbox')input.checked=true;else input.value=value;
      label.append(input);line.append(label);return input;
    }
    line.append(selection);
    const start=field('Start','time','18:00'),end=field('End','time','22:00');
    const days=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>field(d,'checkbox'));
    line.rule=()=>({days:days.flatMap((d,i)=>d.checked?[i]:[]),identity:selection.value,
      enabled:true,start:start.value,end:end.value});
    line.append(button('Remove',()=>{line.remove();invalidate();}));
    windows.append(line);invalidate();
  }
  cc('add-window').onclick=run(()=>testWindow());
  cc('forecast').onclick=run(()=>window.ccForecast({owner:'native',zone:cc('timezone').value,
    rules:[...windows.children].map(line=>line.rule())}));
  function localTime(event){
    const [date,time]=event.time.split('T'),hour=Number(time.slice(0,2));
    return date+' '+(hour%12||12)+time.slice(2,5)+(hour<12?' AM ':' PM ')+event.abbreviation+' (UTC'+time.slice(5)+')';
  }
  function actionLabel(id){
    if(id==='off')return 'Lights off';
    if(id?.startsWith('native:'))return actual?.native.find(n=>n.scheduleID===id)?.name||'Controller preset (verify)';
    return Object.keys(model?.identities||{}).find(k=>model.identities[k]===id);
  }
  window.ccForecast=run(async plan=>{
    invalidate();
    const version=forecastVersion,revision=model.revision;
    cc('test-week').scrollIntoView({block:'start'});
    const out=cc('week-result');
    out.textContent='Checking windows…';
    try{
      const reply=await dashboardRequest('week/forecast',{method:'POST',body:JSON.stringify({revision,plan,date:cc('date').value})});
      const {events}=await reply.json();
      if(version!==forecastVersion)return;
      const minutes=events.reduce((sum,event)=>sum+(event.identity&&event.identity!=='off'?event.minutes:0),0);
      out.textContent=events.length?'Simulation · '+plan.zone+' · '+Math.floor(minutes/60)+' h '+minutes%60+' min scheduled over eight days. Initial state and changes only. No lights controlled.':'No enabled windows.';
      for(const event of events){
        const name=Object.keys(model.identities).find(k=>model.identities[k]===event.identity);
        const li=node('li',localTime(event)+' · '+(name||actionLabel(event.identity)||'Outside window')+' ');
        if(name)li.append(button('Preview',async()=>{
          if(model.revision!==revision)throw Error('Library changed. Simulate again.');
          await lib.write('preview',{preset:doc.presets[name]});go('preview');
        }));
        agenda.append(li);
      }
    }catch(e){if(version===forecastVersion)out.textContent=e.message;}
  });
  function refresh(){
    invalidate();
    model=lib.result;doc=model.document;
    if(!dirty){groups=clone(savedGroups());selected.clear();renderMap();}
    if(!photos){
      photos=houseViews({cc,layout:savedGroups,original:()=>doc.originalMap||savedGroups(),editable:()=>!dirty,flatten});
      run(photos.open)();
    }
    motions=clone(doc.motions||{});
    cc('apply-motion').disabled=!Object.keys(motions).length;
    cc('motion').replaceChildren(...Object.keys(motions).map(n=>new Option(n,n)));
    cc('bulb').max=total();
    checkBulb();
    cc('total').textContent=savedGroups().length+' zones · '+total()+' bulbs';
    $('sim').querySelector('h2').textContent=doc.zones.length+' wiring runs · '+total()+' bulbs';
    summary.querySelector('p').textContent=doc.zones.length+' physical runs in wiring order.';
    wiring.querySelector('summary').textContent='Wiring names and boundaries';
    wiring.querySelector('p').textContent='Review changes carefully. Physical order and total count must match the approved installation.';
    const categories=new Set(Object.values(doc.presets).map(p=>p.Category).filter(Boolean));
    const filter=cc('category-filter'), previous=filter.value;
    filter.replaceChildren(new Option('All categories',''),...Array.from(categories).sort().map(c=>new Option(c,c)));
    if(categories.has(previous))filter.value=previous;
    listing();
  }
  function checkBulb(){
    const input=cc('bulb');
    cc('isolate').disabled=!model||!input.checkValidity();
    const zone=doc?.zones.find(z=>z.Start<=input.valueAsNumber && z.End>=input.valueAsNumber);
    cc('run-name').textContent=cc('isolate').disabled?'Choose a whole bulb number from 1 to '+input.max:zone?.Name||'';
  }
  cc('bulb').oninput=checkBulb;
  cc('isolate').onclick=run(async()=>{
    const n=cc('bulb').valueAsNumber;
    await lib.write('preview',{preset:{Colors:[cc('lamp').value],Targets:[[n,n]]}});
  });
  document.addEventListener('cc-library',refresh);
  if(lib.result){refresh();lib.edit(lib.name);}
  function activity(items){
    cc('events').replaceChildren(...items.map(e=>node('li',new Date(e.time).toLocaleTimeString()+' · '+e.message)));
  }
  document.addEventListener('cc-reviewed',()=>{if(page==='designs')notice('Controller presets refreshed.');});
  document.addEventListener('cc-error',e=>{
    cc('diagnostic').textContent=e.detail;notice(e.detail);
    cc('events').prepend(node('li',e.detail));
  });
  document.addEventListener('cc-state',e=>{
    actual=e.detail;
    cc('executions').replaceChildren(...(actual?.executions||[]).map(event=>
      node('li',new Date(event.time).toLocaleString()+' · '+event.message)));
    if(actual&&!actual.executions)cc('executions').textContent='History unavailable. Check storage before arming.';
    cc('connection').classList.toggle('live',!!actual);
    cc('connection').textContent=actual?'Physical lights · '+(actual.armed?'Automation armed':'Automation paused'):'Review required';
    cc('current').textContent=actual?$('edge-actual').textContent:'Not verified';
    cc('match').textContent='';cc('next').textContent='No verified local plan';
    listing();
    if(!actual){
      cc('plan-next').textContent='';
      cc('owner').textContent='Review the controller to see schedule ownership. Native schedules stay on the controller.';
      cc('diagnostic').textContent='Controller status unavailable. Connect or review again.';
      return;
    }
    const effect=actual.effect;
    cc('current').textContent='Last review · '+['Off','Manual','Native Timer'][actual.mode]+(effect?' · '+effect.brightness+'/255':'');
    cc('match').textContent=actual.matches.length===1?'Matches '+actual.matches[0]:effect?'Effect mode '+effect.mode+' · no unique match':'';
    cc('diagnostic').textContent=actual.name+' · '+actual.firmware+' · '+(actual.matched?'Wiring approved':'Approval required');
    const upcoming=actual.upcoming;
    const nextName=upcoming&&actionLabel(upcoming.identity);
    cc('next').textContent=upcoming?(actual.armed?'':'Paused · ')+(upcoming.identity?nextName||'Missing preset':'Off')+' · '+localTime(upcoming):'No upcoming change in forecast';
    cc('plan-next').textContent='Saved host plan · '+cc('next').textContent;
    cc('owner').textContent=(actual.plan.owner==='dashboard'?'Companion':'Native Timer')+' selected · '+actual.note+' · Native rules enabled: '+(actual.daily??'unknown')+'. Native times are managed on the controller.';
    activity(actual.history);
  });
  cc('access').textContent=edge?(location.protocol==='https:'?'Private mobile session · 30 minute expiry':'Local desktop session'):'Offline preview · no controller access';
  files.querySelector('p').textContent='Merge adds missing designs and refuses name conflicts. Full replacement creates new identities. Export first. Never select a credentials file.';
  files.append(button('Merge library file',async()=>{
    const raw=await lib.file('file');
    if(confirm('Add missing presets from the selected library?')){await lib.write('merge',{document:raw});location.reload();}
  }));
  cc('rollback').onclick=run(async()=>{
    const res=await dashboardRequest('library/backup');
    if(!res.ok)throw Error('Previous version unavailable.');
    const {changes}=await res.json();
    if(confirm('Restore the previous library? Added since: '+changes.added.join(', ')+'. Removed: '+changes.removed.join(', ')+'. Updated: '+changes.updated.join(', ')+'. Current version becomes the backup.')){
      await lib.write('rollback',{});location.reload();
    }
  });
  window.addEventListener('beforeunload',e=>{if(dirty||editing){e.preventDefault();e.returnValue=true;}});
  route();
})();
