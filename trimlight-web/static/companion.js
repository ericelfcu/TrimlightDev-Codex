// Separate command channel. Simulator clicks never use these routes.
(() => {
  'use strict';
  const el = id => document.getElementById('edge-' + id);
  const mobile = location.protocol === 'https:';
  const expected = document.querySelector('meta[name="companion-origin"]')?.content;
  if (!isSimulation || !csrf || location.origin !== expected ||
      (!mobile && location.origin !== 'http://127.0.0.1:5003')) throw Error('Invalid Companion origin');
  const show = (text, error=false) => {
    el('result').textContent = text;
    el('result').dataset.error = error ? 'yes' : 'no';
  };
  let session, state, library, devices, zones, busy=false, linked=false, dirty=false;
  const modes = ['Off','Manual','Native timer'];
  async function request(action, body={}) {
    const reply = await fetch(ingressBase+'/edge/api/' + action, {
      method:'POST', mode:'same-origin', redirect:'error', cache:'no-store',
      headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify(action === 'info' ? {} : {session,...body})
    });
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) {
      const hint=reply.status===401?'Session expired. Reload and sign in again.':
        reply.status===403?'Access refused. Reopen the approved address in a regular browser with cookies enabled. Sign in and review again.':
        'Host unavailable. Check the running server, then reload and review playback.';
      throw Error(data.error || hint);
    }
    return data;
  }
  function controls(ok) {
    el('evening').disabled = el('playback').disabled = el('schedule').disabled = !ok;
    el('controls').disabled = !ok || (state.backup && !state.canRestore);
  }
  function mode(live) {
    linked = live;
    document.getElementById('edge').dataset.live = live ? 'yes':'no';
    el('title').textContent = live ? 'Live controller' : 'Offline simulator';
    el('discover').hidden = live;
    for (const id of ['connected','stop','refresh']) el(id).hidden = !live;
    el('picker').hidden = true;
    controls(false);
    if (!live) {
      state = null;
      document.dispatchEvent(new CustomEvent('cc-state',{detail:null}));
      el('status').textContent = 'No controller selected. Discovery reads your account without changing lights.';
    }
  }
  function fail(error) {
    document.dispatchEvent(new CustomEvent('cc-state',{detail:null}));
    state = null; // Pause polling until review so the diagnostic stays visible.
    controls(false);
    el('pause').disabled=!linked; // Allow a local safety stop even after a failed read.
    el('actual').textContent='Playback unverified';el('note').textContent='Review the current state to continue.';
    el('status').textContent = 'Controls locked. Review current state before sending.';
    const message=error instanceof TypeError?'Connection lost. Check the host and network. Review playback before another command.':error.message;
    el('handoff').textContent='Host schedule status unknown. Review current state before continuing.';
    show(message, true);
    document.dispatchEvent(new CustomEvent('cc-error',{detail:message}));
    el('result').scrollIntoView({block:'nearest'});
  }
  async function run(fn) {
    if (busy) {show('Controller request pending. Wait for review before another action.');return;}
    busy = true;
    const buttons = [...document.querySelectorAll('#edge button:not(:disabled)')];
    buttons.forEach(button => button.disabled=true);
    el('status').setAttribute('aria-busy','true');
    try { await fn(); }
    catch (error) { fail(error); }
    finally {
      busy = false;
      buttons.forEach(button => button.disabled=false);
      el('status').removeAttribute('aria-busy');
      if (state) updateButtons();
      else if(devices&&!el('picker').hidden)selection();
    }
  }
  const on = (id,fn) => el(id).onclick = () => run(fn);
  function updateButtons() {
    el('restore').disabled = !state.canRestore;
    el('forget').disabled = !state.backup;
    el('resume').disabled = !state.canResume;
    el('view').disabled = !state.native.some(item=>item.playable && String(item.id)===el('native').value);
    const name = el('preset').selectedOptions[0]?.text;
    el('send').disabled = !el('preset').value || !!library.limits?.[name];
    el('send').textContent = library.limits?.[name] ? 'Preview only' : 'Activate on lights';
    const blockers=[];
    el('evening').disabled=!state.matched||state.armed||el('rules').children.length>=32;
    el('handoff').textContent=!state.matched?'Controller approval required.':
      state.daily!==0?'Host automation blocked · '+(state.daily===null?'Native rule count unknown.':state.daily+' native daily rule(s) enabled.')+
        ' Keep Native ownership. You can save and simulate drafts. This app cannot disable native timers. Have them disabled independently and review again to verify zero. Switching Off alone does not disable rules.':
      state.mode===2?'Zero enabled rules verified. Leave Native Timer before arming.':
      'Zero enabled native rules verified · '+modes[state.mode]+' · '+state.note;
    if(!state.matched)blockers.push('Review layout approval');
    if(dirty)blockers.push('Save changes first');
    if(state.plan.owner!=='dashboard')blockers.push('Native ownership selected');
    if(!state.plan.rules.some(r=>r.enabled))blockers.push('No enabled windows');
    if(state.daily!==0||state.mode===2)blockers.push('Native Timer active or rules not verified disabled');
    if(state.backup)blockers.push('Resolve playback snapshot');
    el('arm').disabled=!!blockers.length;
    el('arm-help').textContent=state.armed?'Automation armed. Pause before editing.':blockers.join(' · ');
    el('dim').disabled=state.mode!==1||!state.effect;
    const count=zones.filter(z=>z.check.checked).length;
    const blocked=count>0&&count<zones.length&&state.mode!==0&&
      !(state.mode===1&&state.effect?.category===1&&state.effect.mode===0);
    el('fill').disabled=!count;
    el('apply').disabled=el('dark').disabled=!count||blocked;
    el('zone-help').textContent=blocked?'Select every zone or review static Manual lighting or Off before changing part of the house.':
      count+' of '+zones.length+' selected · Fill only edits the color fields.';
    el('pause').disabled = !state.armed;
  }
  function presets(select, value) {
    const items = Object.entries(library.identities).map(([name,id]) => new Option(name,id));
    select.replaceChildren(...items);
    if (value) {
      if (!items.some(o => o.value === value)) select.add(new Option('Missing preset — replace or remove',value));
      select.value = value;
    }
  }
  function field(row,text,type,value) {
    const label = document.createElement('label');
    const input = document.createElement(type === 'select' ? 'select':'input');
    if (type !== 'select') input.type = type;
    if (type === 'checkbox') input.checked = value;
    else if (value !== undefined) input.value = value;
    label.append(input, text);
    row.append(label);
    return input;
  }
  function row(parent) {
    const node = document.createElement('div');
    node.className = 'row';
    el(parent).append(node);
    return node;
  }
  function edited() {
    dirty=true; updateButtons();show('Unsaved schedule edits · automation unchanged');
    document.dispatchEvent(new Event('cc-plan-edited'));
  }
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=true;}});
  let scheduleSources=[];
  function addRule(rule={days:[0,1,2,3,4,5,6],enabled:false,start:'18:00',end:'22:00'}) {
    const node = row('rules');
    const enabled = field(node,'Enabled','checkbox',rule.enabled);
    const select = field(node,'Preset','select');
    presets(select);
    select.add(new Option("Lights off","off"));
    for(const item of scheduleSources)if(item.scheduleID)
      select.add(new Option('Controller · '+item.name+' #'+item.id,item.scheduleID));
    if(rule.identity){
      select.value=rule.identity;
      if(!select.value)select.add(new Option('Missing or changed · replace',rule.identity,true,true));
    }
    for(const item of select.options){
      if(library.limits?.[item.text]){item.disabled=true;item.text+=' · preview only';}
    }
    if(!rule.identity)select.selectedIndex=Array.from(select.options).findIndex(o=>!o.disabled);
    const start=field(node,'Start','time',rule.start), end=field(node,'End','time',rule.end);
    const days = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((d,i) =>
      field(node,d,'checkbox',rule.days.includes(i)));
    const advanced=document.createElement('details');
    const summary=document.createElement('summary');
    summary.textContent='Calendar, priority and brightness';
    advanced.append(summary);
    const first=field(advanced,'First date','date',rule.first||'');
    const last=field(advanced,'Last date','date',rule.last||'');
    const annual=field(advanced,'Repeat dates annually','checkbox',!!rule.annual);
    const priority=field(advanced,'Priority (highest wins)','number',rule.priority??0);
    priority.min=0;priority.max=99;
    const level=field(advanced,'Local brightness (blank keeps preset)','number',rule.brightness??'');
    level.min=0;level.max=255;
    advanced.open=Boolean(rule.first||rule.last||rule.priority||rule.brightness!==undefined);
    node.append(advanced);
    const remove = document.createElement('button');
    remove.textContent='Remove';
    remove.onclick=()=>{ node.remove(); edited(); };
    node.append(remove);
    node.readRule=()=>({enabled:enabled.checked,identity:select.value,start:start.value,end:end.value,
      ...(priority.valueAsNumber?{priority:priority.valueAsNumber}:{}),
      ...(first.value?{first:first.value}:{}),...(last.value?{last:last.value}:{}),
      ...(annual.checked?{annual:true}:{}),...(level.value?{brightness:level.valueAsNumber}:{}),
      days:days.flatMap((d,i)=>d.checked?[i]:[])});
  }
  function buildZones() {
    el('zones').replaceChildren();
    zones = [...library.document.zones].sort((a,b)=>a.Zone-b.Zone).map(zone => {
      const node = row('zones');
      const check = field(node,zone.Name+' · '+zone.Start+'–'+zone.End,'checkbox',false);
      check.onchange=()=>updateButtons();
      const color = field(node,'','color','#007aff');
      const level = field(node,'','number',255);
      level.min=0; level.max=255;
      color.setAttribute('aria-label',zone.Name+' color');
      level.setAttribute('aria-label',zone.Name+' brightness');
      return {check,color,level,zone:Number(zone.Zone)};
    });
  }
  function render(actual) {
    document.dispatchEvent(new CustomEvent('cc-state',{detail:actual}));
    state=actual;
    const effect = state.effect;
    el('status').textContent = state.name+' · '+state.firmware+' · '+(state.matched?'Identity and layout approved':'Layout mismatch — writes blocked');
    el('actual').textContent = 'Last read: '+modes[state.mode]+(effect?
      ' · '+(effect.category?'Custom mode':'Built-in')+' '+effect.mode+' · brightness '+effect.brightness:'');
    el('note').textContent = state.note+' Native daily rules enabled: '+(state.daily ?? 'unknown')+
      (state.backup?' · Original playback captured':'');
    el('playback').hidden = !state.backup;
    el('resume').hidden = !state.canResume;
    el('recovery').textContent = state.backup ? 'Original playback: '+modes[state.originalMode]+'. '+
      (state.canRestore ? 'Restore previous state is available. You can keep changing presets.' :
       state.canResume ? 'Playback changed or was not verified. Check the lights and make sure no other app is in control before continuing.' :
       'Native settings changed or unavailable. Live commands locked. Check the controller before discarding playback.') : '';
    controls(state.matched && !state.armed);
    updateButtons();
  }
  async function review(actual) {
    controls(false);
    const result = actual || await request('status');
    const response = await dashboardRequest('library');
    library = await response.json();
    if (library.recovery || result.revision !== library.revision) throw Error('Library changed. Reload to review.');
    presets(el('preset'));
    el('native').replaceChildren(...result.native.map(e=>new Option(e.name+' · #'+e.id,e.id)));
    const animations = await (await dashboardRequest('animations')).json();
    el('animation').replaceChildren(...animations.builtin.map(e=>new Option(e.name,e.mode)));
    buildZones();
    el('owner').value=result.plan.owner;
    el('tz').value=result.plan.zone;
    el('rules').replaceChildren();
    scheduleSources=result.native;
    result.plan.rules.forEach(addRule);
    dirty=false;
    document.dispatchEvent(new Event('cc-plan-edited'));
    render(result);
  }
  function selection() {
    const device=devices.devices.find(d=>d.key===el('device').value);
    el('connect').disabled=!device?.online || !device.approved;
    el('pin').textContent=device?'Compare with your locally approved controller and layout. Pin: '+device.key+':'+devices.layout:'No controllers found.';
  }
  el('device').onchange=selection;
  on('discover',async()=>{
    el('picker').hidden=true;
    devices=await request('discover');
    el('device').replaceChildren(...devices.devices.map(d=>new Option(
      d.name+' · '+d.firmware+' · '+(d.online?'Online':'Offline')+' · '+d.key.slice(0,12),d.key)));
    el('picker').hidden=false;
    selection();
    show('Select a controller. Unapproved devices require a local pin and restart.');
  });
  on('connect',async()=>{
    const actual=await request('connect',{key:el('device').value});
    session=actual.session;
    mode(true);
    show('Connected. No lighting changes sent.');
    await review(actual);
  });
  el('logout').hidden = !mobile;
  on('logout',async()=>{
    const reply = await fetch(ingressBase+'/mobile/logout', {method:'POST', mode:'same-origin', redirect:'error',
      headers:{'X-CSRF-Token':csrf}});
    if (!reply.ok && reply.status!==401) throw Error('Sign out failed. Close this tab.');
    if(ingressBase){
      document.body.textContent='Control Center closed. Sign out of Home Assistant on shared devices.';
      return;
    }
    location.replace('/');
  });
  on('stop',async()=>{
    // A failed read clears state. Request only local session information to
    // allow disconnect without another physical read or a stale generation.
    const reviewed=state||await request('info');
    if(reviewed.session!==session)throw Error('Connection changed. Reload this page.');
    if (!confirm('Disconnect and pause automation? Current lights stay unchanged.'+
        (reviewed.backup?' The restoration snapshot will be discarded.':'')+
        (dirty?' Unsaved weekly edits will be lost.':''))) return;
    session=(await request('disconnect',reviewed.shared?{generation:reviewed.generation}:{})).session;
    dirty=false;
    mode(false);show('Disconnected.');
  });
  on('refresh',async()=>{
    if (dirty && !confirm('Discard unsaved schedule changes and reload?')) return;
    await review();show('Current controller state reviewed.');
    document.dispatchEvent(new Event('cc-reviewed'));
  });
  on('pause',async()=>{ show((await request('pause')).message); await review(); });
  async function send(action,body,description) {
    if(action==='preset'){
      const name=Object.keys(library.identities).find(k=>library.identities[k]===body.identity);
      if(library.document.presets[name]?.Targets)description+=' Unselected bulbs will turn off.';
    }
    if (!confirm(state.name+' · '+state.key.slice(0,12)+'\n'+description)) return;
    const response=await request(action,{...body,confirm:true,state:state.state,
      planRevision:state.planRevision,revision:state.revision});
    if (action==='resume') session=response.session;
    show(response.message);
    if (action==='save') await review();
    else render(await request('status'));
  }
  for (const [id,value] of [['on',1],['off',0],['timer',2]]) {
    on(id,()=>send('mode',{mode:value},'Switch physical lights to '+modes[value]+'?'));
  }
  on('restore',()=>send('restore',{},'Restore captured physical playback?'));
  on('resume',()=>send('resume',{},'Take control from the reviewed '+modes[state.mode]+
    ' state? Confirm the lights are stable and no other app is making changes. This keeps original playback, sends no lighting command and requires other tabs to reload.'));
  on('forget',()=>send('forget',{},'Discard the original playback snapshot without changing lights?'));
  el('preset').onchange=el('native').onchange=updateButtons;
  if (document.getElementById('cc')) {
    window.ccNative = (item,review) => run(async()=>{
      if(!state || state!==review || !state.native.includes(item) || !item.playable ||
         !state.matched || state.armed || (state.backup && !state.canRestore))
        throw Error('Review controller playback before activating this preset.');
      await send('native',{id:item.id},'Activate controller preset #'+item.id+' · '+item.name+' on physical lights?');
    });
    window.ccPhysical = (identity, revision, schedule=false) => run(async()=>{
      if (!state || !state.matched || state.armed || state.revision!==revision ||
          library.revision!==revision || !Object.values(library.identities).includes(identity))
        throw Error('Review current state again before using this preset.');
      if (schedule) {
        addRule({days:[0,1,2,3,4,5,6],enabled:false,start:'18:00',end:'22:00',identity});
        edited();
        return;
      }
      const name = Object.keys(library.identities).find(key=>library.identities[key]===identity);
      if (library.limits?.[name] || state.backup && !state.canRestore)
        throw Error('Review playback or choose a supported design.');
      await send('preset',{identity},'Activate '+name+' on the physical lights?');
    });
  }
  on('send',()=>send('preset',{identity:el('preset').value},'Send '+el('preset').selectedOptions[0].text+' to physical lights?'));
  on('view',()=>send('native',{id:Number(el('native').value)},'Activate native effect '+el('native').selectedOptions[0].text+'?'));
  on('dim',()=>send('brightness',{brightness:el('brightness').valueAsNumber},'Change physical brightness?'));
  on('animate',()=>send('builtin',{mode:Number(el('animation').value),speed:el('speed').valueAsNumber,
    brightness:el('brightness').valueAsNumber,pixelLen:el('length').valueAsNumber,reverse:el('reverse').checked},
    'Send built-in animation to physical lights?'));
  for (const id of ['all','none','fill']) on(id,()=>{
    for (const z of zones) {
      if (id==='fill') { if (z.check.checked) z.color.value=el('color').value; }
      else z.check.checked=id==='all';
    }
  });
  for (const id of ['apply','dark']) on(id,()=>{
    const changes=zones.filter(z=>z.check.checked).map(z=>({zone:z.zone,color:z.color.value,
      brightness:id==='dark'?0:z.level.valueAsNumber}));
    return send('zones',{changes},'Change '+changes.length+' physical zones?');
  });
  const draftPlan=()=>({owner:el('owner').value,zone:el('tz').value,
    rules:[...el('rules').children].map(node=>node.readRule())});
  if(document.getElementById('cc')){
    const simulate=document.createElement('button');
    simulate.textContent='Simulate weekly draft';simulate.id='edge-simulate';
    simulate.onclick=()=>window.ccForecast(draftPlan());
    el('save').before(simulate);
  }
  function copyDraft(data) {
    const name=Object.keys(library.identities).find(n=>library.identities[n]===data.identity);
    if(!name || library.limits?.[name] || data.version!==1 || ![1,2,3].includes(data.repetition) ||
       ![data.start,data.end].every(t=>typeof t==='string' && /^([01]\d|2[0-3]):[0-5]\d$/.test(t)) ||
       data.start===data.end || data.name!==name) {
      show('Draft unavailable. Check the saved local preset, times and live compatibility.',true);return;
    }
    const days=[null,[0,1,2,3,4,5,6],[0,1,2,3,4],[5,6]][data.repetition];
    if(!confirm('Copy '+name+' · '+data.start+' – '+data.end+' · '+el('tz').value+
      ' as a disabled draft? Review the days and simulate before enabling.'))return;
    addRule({identity:data.identity,start:data.start,end:data.end,enabled:false,days});
    edited();
  }
  el('draft').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';
    if(!file)return;
    try{
      if(file.size>4096)throw Error();
      const draft=JSON.parse(await file.text());
      if(!state||state.armed)throw Error();
      copyDraft(draft);
    }catch{show('Choose a valid simulator schedule file.',true);}
  };
  el('schedule').oninput=edited;
  on('evening',()=>{
    addRule({days:[0,1,2,3,4,5,6],enabled:true,start:'17:00',end:'23:00'});
    edited();
    el('rules').lastElementChild.querySelector('select').focus();
  });
  on('add',()=>{addRule();edited();});
  on('save',async()=>{
    const plan=draftPlan();
    const response=await request('validate',{plan});
    if(response.problem){
      show(response.problem,true);
      el('result').scrollIntoView({block:'nearest'});
      return;
    }
    // Discard a validation result if inputs changed while it was pending.
    if(JSON.stringify(plan)!==JSON.stringify(draftPlan()))return show('Draft changed. Save again.',true);
    await send('save',{plan},'Replace this controller’s local schedule? Automation stays paused.');
  });
  on('arm',()=>send('arm',{},'Take control from Native Timer for '+state.plan.zone+'? Only arm after checking native timers are disabled. This authorizes physical writes, including current windows and Off actions. Lights turn off at the end. Closing this tab will not pause automation.'));
  let watching=false;
  async function checkHousehold(){
    if(!linked||busy||watching||!state||document.hidden)return;
    watching=true;
    const previous=state;
    try{
      const reply=await fetch(ingressBase+'/edge/changes',{mode:'same-origin',cache:'no-store',redirect:'error'});
      if(!reply.ok)throw Error('Access expired. Sign in again.');
      const latest=await reply.json();
      if(busy||state!==previous)return;
      if(latest.session!==session)throw Error('Connection changed. Reload this page.');
      if(latest.revision!==state.revision||latest.generation!==state.generation){
        if(dirty)throw Error('Household changed. Review again before editing.');
        await run(()=>review());
      }
    }catch(error){if(!busy&&state===previous)fail(error);}
    finally{watching=false;}
  }
  run(async()=>{
    const info=await request('info');
    if(ingressBase){
      const manage=document.createElement('a');
      manage.textContent='Home Assistant setup';manage.href=ingressBase+'/manage/';
      document.querySelector('#cc nav').append(manage);
      el('logout').textContent='Close Control Center';
    }
    if(info.family && document.querySelector("#cc nav")){
      const link=document.createElement("a");link.href=ingressBase?ingressBase+'/house/':info.family;link.rel="noopener noreferrer";
      if(!ingressBase)link.target='_blank';link.textContent=ingressBase?"Family Home":"Family Home · HTTP";document.querySelector("#cc nav").append(link);
    }
    session=info.session;
    mode(Boolean(info.key));
    if (info.recovery) {
      el('discover').hidden=true;
      show('Recover the local library in Preset Studio first.',true);
    } else if (linked) await review();
  });
  setInterval(()=>{
    if (!linked || busy || !state) return;
    run(async()=>{
      const fresh=await request('status');
      if (fresh.revision!==state.revision || fresh.planRevision!==state.planRevision ||
          (!state.armed && fresh.state!==state.state)) throw Error('State changed. Review current state.');
      render(fresh);
    });
  },30000);
})();
