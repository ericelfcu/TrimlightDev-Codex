'use strict';
const el=id=>document.getElementById(id);
let current, pending=false, joined=false;
function note(text){el('notice').textContent=text;}
function signedIn(value){
  joined=value;
  el('welcome').hidden=value;
  el('app').hidden=el('leave').hidden=!value;
  if(!value){
    current=null;
    el('sample').close();
    for(const id of ['checks','favorites','saved','windows'])el(id).replaceChildren();
    el('name').value='';
  }
}
async function post(path,data={}){
  const r=await fetch('./'+path,{method:'POST',mode:'same-origin',redirect:'error',cache:'no-store',
    headers:{'Content-Type':'application/json','X-Home':'1'},body:JSON.stringify(data)});
  if(r.status===401){signedIn(false);throw Error('Open My Lights again to continue.');}
  if(r.status===429)throw Error('Too many attempts. Please wait five minutes.');
  if(r.status===403)throw Error('Check the home address, Wi-Fi and family PIN.');
  if(!r.ok){
    if(r.status===409)throw Error((await r.json()).message);
    throw Error('Request could not be verified. Check your lights and refresh before continuing.');
  }
  return r.json();
}
function controls(){
  const locked=pending||!current?.ticket||current.locked;
  for(const id of ['on','off','automatic','dim','save','paint','brightness'])el(id).disabled=locked;
  el('automatic').disabled ||= !current?.automatic;
  el('dim').disabled=el('brightness').disabled=locked||current?.mode!==1;
  const count=el('checks').querySelectorAll(':checked').length;
  el('paint').disabled ||= !count || (count!==current?.areas?.length&&!current?.partial);
  el('refresh').disabled=el('leave').disabled=pending;
  for(const b of document.querySelectorAll('[data-light]'))b.disabled=locked;
  for(const b of document.querySelectorAll('[data-preview]'))b.disabled=pending||!current?.ticket;
}
function run(fn){
  if(pending)return;
  pending=true;controls();
  return (async()=>{
    try{await fn();}
    catch(e){current=null;el('status').textContent='Review needed';el('state').textContent='Status unknown';el('details').textContent='';
      note(e instanceof TypeError?'Connection interrupted. Check the lights before refreshing.':e.message);}
    finally{pending=false;controls();}
  })();
}
function node(tag,text){const x=document.createElement(tag);x.textContent=text;return x;}
function button(text,key,handler){
  const b=node('button',text);b.dataset[key]='';b.onclick=handler;return b;
}
function sample(item){
  run(async()=>{
    const source=item.number===undefined?{action:'preview',name:item.name}:{action:'preview_saved',number:item.number};
    const {frame}=await post('do',{ticket:current.ticket,...source});
    el('caption').textContent=item.name;
    const ctx=el('strip').getContext('2d'),cols=Math.ceil(Math.sqrt(frame.length*3));
    ctx.clearRect(0,0,480,150);
    frame.forEach((rgb,i)=>{
      ctx.fillStyle='#'+rgb.toString(16).padStart(6,'0');
      ctx.beginPath();ctx.arc((i%cols+.5)*480/cols,(Math.floor(i/cols)+.5)*150/Math.ceil(frame.length/cols),
        Math.min(6,140/cols),0,Math.PI*2);ctx.fill();
    });
    el('sample').showModal();
    await refresh();
  });
}
function designs(items){
  const groups=new Map();
  for(const p of items){
    const k=p.favorite?'Favorites':p.category;
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(p);
  }
  el('favorites').replaceChildren();
  for(const k of [...groups.keys()].sort((a,b)=>a==='Favorites'?-1:b==='Favorites'?1:a.localeCompare(b))){
    const section=node('section',''),grid=node('div','');grid.className='grid';
    section.append(node('h2',k),grid);el('favorites').append(section);
    for(const p of groups.get(k)){
      const card=node('article','');
      card.append(node('strong',p.name),button('Preview','preview',()=>sample(p)));
      if(p.playable)card.append(button('Light up','light',()=>send('preset',{name:p.name},
        'Light the house with '+p.name+'?'+(p.partial?' Bulbs outside this design turn off.':''))));
      else card.append(node('small','Preview only'));
      grid.append(card);
    }
  }
}
async function refresh(force=false){
  const r=await post('review',force?{refresh:true}:{});
  const previous=current;
  current=r;
  el('status').textContent=r.status;
  el('state').textContent=r.ticket?['Lights off',r.current||'Lights on','Automatic schedule'][r.mode]:'Waiting for your lights';
  el('details').textContent=!r.ticket?'Check Wi-Fi or ask the administrator to review setup.':
    r.locked?'Administrator review required or weekly schedule running.':
    'Last review · '+(r.mode===1&&r.brightness!==null?r.brightness+'% brightness':'Ready');
  if(previous?.brightness!==r.brightness)el('brightness').value=r.brightness??50;
  el('brightness').oninput();
  if(JSON.stringify(r.areas)!==JSON.stringify(previous?.areas)){
    el('checks').replaceChildren();
    (r.areas||[]).forEach((name,i)=>{
      const l=node('label',''),box=node('input','');box.type='checkbox';box.value=i+1;
      box.onchange=controls;l.append(box,name);el('checks').append(l);
    });
  }
  if(JSON.stringify(r.designs)!==JSON.stringify(previous?.designs))designs(r.designs||[]);
  el('controller').hidden=!r.saved?.length;
  if(JSON.stringify(r.saved)!==JSON.stringify(previous?.saved)){
    el('saved').replaceChildren();
    for(const item of r.saved||[]){
      const card=node('article',''),title=item.name+' · #'+item.number;
      card.append(node('strong',title));
      if(item.preview)card.append(button('Preview','preview',()=>sample(item)));
      card.append(button('Light up','light',()=>send('saved',{number:item.number},'Use saved design '+title+' on the real lights?')));
      el('saved').append(card);
    }
  }
  const weekdays=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
  el('windows').replaceChildren(...(r.windows||[]).map(w=>node('li',w.name+' · '+
    w.days.map(i=>weekdays[i]).join(', ')+' · '+w.start+' – '+w.end+' '+r.zone+(w.first||w.last?' · '+(w.first||'…')+' to '+(w.last||'…')+(w.annual?' annually':''):'')+' · priority '+w.priority)));
  el('timing').textContent=(r.running?'Home automation running. ':r.armed?'Home automation armed. ':r.timer?'Native Timer running. ':'Automation paused. ')+
    (r.nextTime?(r.armed?'Next local change ':'Paused local plan · ')+r.nextTime:'');
}
function send(action,params,message){
  if(!current?.ticket||pending||!confirm(message))return;
  run(async()=>{
    note('Working…');
    const result=await post('do',{action,...params,confirm:true,ticket:current.ticket});
    note(result.message);
    await refresh();
  });
}
el('brightness').oninput=()=>el('percent').textContent=el('brightness').value+'%';
el('join').onsubmit=e=>{e.preventDefault();run(async()=>{
  const pin=el('pin').value;el('pin').value='';
  await post('join',{pin});signedIn(true);note('');await refresh();
});};
el('leave').onclick=()=>run(async()=>{await post('leave');location.reload();});
el('refresh').onclick=()=>run(async()=>{note('');await refresh(true);});
el('close').onclick=()=>el('sample').close();
el('on').onclick=()=>send('on',{},'Turn on your real lights?');
el('off').onclick=()=>send('off',{},'Turn off your real lights?');
el('automatic').onclick=()=>send('automatic',{},'Return the lights to their regular automatic schedule?');
el('dim').onclick=()=>send('brightness',{percent:+el('brightness').value},'Change brightness to '+el('percent').textContent+'?');
el('paint').onclick=()=>send('areas',{rows:[...el('checks').querySelectorAll(':checked')].map(x=>+x.value),
  color:el('color').value},'Change the selected areas on your real lights?');
el('save').onclick=()=>run(async()=>{
  if(!el('name').value.trim()){note('Give your design a name first.');return;}
  const result=await post('do',{action:'create',ticket:current.ticket,name:el('name').value.trim(),
    colors:[el('first').value,el('second').value]});
  note(result.message);el('name').value='';await refresh();
});
document.addEventListener('visibilitychange',()=>{
  if(joined&&!document.hidden)run(refresh);
});
setInterval(()=>{if(joined&&!document.hidden&&!el('sample').open)run(refresh);},5000);
