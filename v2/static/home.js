"use strict";
const $=q=>document.querySelector(q), main=$("main"), nav=$("nav");
let state, csrf, page="Home", busy=false, photo, previewId=0, timer;
function el(parent,tag,text,cls){
  const node=document.createElement(tag);
  if(text!==undefined)node.textContent=text;
  if(cls)node.className=cls;
  parent.append(node);return node;
}
const row=p=>el(p,"div","","row"), note=(p,t)=>el(p,"p",t);
function panel(p,t){const a=el(p,"section");if(t)el(a,"h2",t);return a;}
function btn(p,t,fn,cls){
  const b=el(p,"button",t,cls);b.type="button";
  b.onclick=async()=>{try{await fn();}catch(e){error(e.message);}};return b;
}
function field(p,t,v="",type="text"){
  const l=el(p,"label",t), i=el(l,"input");i.type=type;
  if(type==="checkbox")i.checked=Boolean(v);else i.value=v;
  return i;
}
function select(p,t,items,val){
  const s=el(el(p,"label",t),"select");
  for(const [value,label] of items)el(s,"option",label).value=value;
  if(val!==undefined)s.value=val;
  return s;
}
const error=t=>$("#error").textContent=t;
async function request(body){
  const res=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF":csrf||""},
    body:JSON.stringify({...body,revision:state?.revision})});
  if(res.status===401&&state){location.reload();throw Error("Session expired");}
  if(!res.ok)throw Error(({401:"Check your account and password.",403:"Access denied or session invalid.",
    409:"State changed, name taken or a schedule depends on this item. Refresh and review before trying again.",
    422:"This layout exceeds 30 segments. Simplify your colors or groups.",429:"Too many attempts. Wait one minute."})[res.status]||
    "Check inputs, overlapping times, controller connectivity and native timers. Review state before another command.");
  return res.json();
}
async function send(op,body={},destination=page){
  if(busy)throw Error("A request is pending. Wait for its result.");
  busy=true;error("");
  try{
    const data=await request({op,...body});
    if(op==="logout"){location.reload();return;}
    [state,csrf]=data;render(destination);
  }finally{busy=false;}
}
$("#login").onsubmit=async e=>{
  e.preventDefault();
  try{await send("login",{name:$("#user").value,password:$("#pass").value});}
  catch(e){error(e.message);}
};
$("#logout").onclick=()=>send("logout").catch(e=>error(e.message));
const doc=()=>state.record.document;
const zones=()=>doc().groups||doc().zones.map(z=>({name:z.Name,ranges:[[z.Start,z.End]],description:"",points:[]}));
const size=()=>Math.max(...doc().zones.map(z=>z.End));
const identities=()=>Object.entries(state.record.identities);
const title=id=>identities().find(([,v])=>v===id)?.[0]||state.native.find(x=>x.scheduleID===id)?.name||(id==="off"?"Off":"Unavailable");
const controls=()=>state.mode!=="observe"&&state.ready&&!state.pending&&!state.conflict;
function activate(identity,brightness){
  const t=state.mode==="practice"?"Practice":"Change physical lights";
  if(confirm(t+" · "+title(identity)+(brightness===undefined?"":" at brightness "+brightness)+"?"))
    return send("activate",{identity,brightness,confirm:true},"Home");
}
function render(target){
  page=target;previewId++;clearInterval(timer);main.replaceChildren();nav.replaceChildren();
  $("#logout").hidden=false;
  $("#mode").textContent=({practice:"Practice · simulated lights",observe:"Observation only",control:"Physical lights"})[state.mode]+" · "+state.user;
  if(!state.record){if(state.admin)setup();else note(main,"Ask an administrator to complete setup.");return;}
  const views={Home:home,Presets:library,Create:designer,Schedules:schedules,Settings:settings};
  for(const name of Object.keys(views))btn(nav,name,()=>render(name)).setAttribute("aria-current",String(name===page));
  if(state.held)note(main,state.held);
  if(state.pending)note(main,"Unconfirmed operation. Ask an administrator to review.");
  el(main,"h1",target);views[target]();
}
function setup(){
  const p=panel(main,"Set up your home");
  note(p,"For an existing household, use the migration tool before creating a new layout.");
  const zone=field(p,"Time zone",Intl.DateTimeFormat().resolvedOptions().timeZone);
  const count=field(p,"Installed bulbs","","number"), runs=el(p,"div");
  function add(){
    const r=row(runs);field(r,"Zone name");field(r,"Bulbs","","number");btn(r,"Remove",()=>r.remove());
  }
  add();btn(p,"Add zone",add);
  btn(p,"Save layout",()=>{
    let end=0;
    const zones=[...runs.children].map((r,i)=>{
      const [a,b]=r.querySelectorAll("input"),n=Number(b.value);
      return {Name:a.value,Zone:i+1,Start:end+1,End:end+=n,Count:n};
    });
    if(end!==Number(count.value))throw Error("Zone counts must equal installed bulbs.");
    return send("setup",{zones,zone:zone.value},"Settings");
  },"accent");
}
function draw(canvas,frame,map=zones(),offset=0){
  const cols=32, ctx=canvas.getContext("2d");
  canvas.width=800;
  canvas.height=photo?Math.round(800*photo.height/photo.width):Math.ceil(frame.length/cols)*25+12;
  if(photo)ctx.drawImage(photo,0,0,800,canvas.height);
  const dot=(x,y,i)=>{
    ctx.beginPath();ctx.arc(x,y,photo?3:8,0,2*Math.PI);
    ctx.fillStyle="#"+(frame[(i+offset)%frame.length]||0).toString(16).padStart(6,"0");
    ctx.fill();ctx.strokeStyle="#73839a";ctx.stroke();
  };
  if(!photo){frame.forEach((_,i)=>dot(i%cols*25+13,Math.floor(i/cols)*25+15,i));return;}
  for(const group of map){
    const pts=group.points||[];
    if(!pts.length)continue;
    const bulbs=group.ranges.flatMap(([a,b])=>Array.from({length:b-a+1},(_,i)=>i+a-1));
    bulbs.forEach((bulb,i)=>{
      const t=i*(pts.length-1)/Math.max(1,bulbs.length-1), a=Math.floor(t),b=Math.min(a+1,pts.length-1);
      const at=k=>(pts[a][k]+(pts[b][k]-pts[a][k])*(t-a))/10000;
      dot(at(0)*800,at(1)*canvas.height,bulb);
    });
  }
}
function next(p){
  note(p,(state.authority?"Automatic":"Paused")+" · "+(state.next?
    title(state.next.identity)+" · "+state.next.time.replace("T"," ")+" "+state.plan.zone:"No event within 370 days"));
}
function home(){
  const p=panel(main,state.mode==="practice"?"Practice lights":"Last reviewed lighting"), a=state.playback;
  note(p,a?["Off","Manual","Native Timer"][a.mode]:"No recent review");
  if(a?.effect)note(p,"Brightness "+a.effect.brightness+" / 255 · Mode "+a.effect.mode);
  if(state.manual)note(p,"Manual selection lasts until the next scheduled event.");
  next(p);
  const f=[];
  if(a?.effect?.category===1)for(const x of a.effect.pixels){
    const rgb=[16,8,0].reduce((n,k)=>n+(Math.floor(((x.color>>k)&255)*a.effect.brightness/255)<<k),0);
    f.push(...Array(x.count).fill(x.disable?0:rgb));
  }
  if(f.length||a?.mode===0)draw(el(p,"canvas"),Array.from({length:size()},(_,i)=>f[i%f.length]||0));
  if(a?.effect?.mode||a?.effect?.category===0)note(p,"Pattern reference only. Motion and built-in output are not measured.");
  const r=row(p);btn(r,"Refresh",()=>send("state"));
  if(state.admin&&state.pin)btn(r,"Review controller",()=>send("review"));
  if(controls()){
    btn(r,"Turn off",()=>activate("off"),"danger");
    if(a?.effect){
      const b=field(p,"Current brightness",a.effect.brightness,"range");
      b.max=255;b.value=a.effect.brightness;
      btn(p,"Apply brightness",()=>confirm("Change brightness of current lights?")&&send("activate",{adjust:true,brightness:+b.value,confirm:true}));
    }
    if(!a||a.mode===0||(a.effect?.category===1&&!a.effect.mode)){
      const zone=select(p,"Individual run",doc().zones.slice().sort((a,b)=>a.Zone-b.Zone).map(z=>[z.Zone-1,z.Name]));
      const color=field(p,"Run color","#ffc477","color"),level=field(p,"Run brightness",128,"number");
      btn(p,"Apply run color",()=>confirm("Change this lighting run?")&&send("activate",{zone:+zone.value,color:color.value,level:+level.value,confirm:true}));
    }
    if(identities().length){
      const options=select(p,"Turn on with",identities().map(([n,id])=>[id,n]));
      const b=field(p,"Brightness · 0–255",a?.effect?.brightness??180,"range");b.max=255;b.value=a?.effect?.brightness??180;
      btn(p,"Turn on at this brightness",()=>activate(options.value,+b.value),"accent");
    }
  }
  const fav=panel(main,"Favorites");
  for(const [name,id] of identities())if(state.favorites.includes(id))btn(fav,name,()=>controls()?activate(id):show(name));
  if(fav.children.length===1)btn(fav,"Browse presets",()=>render("Presets"));
}
async function show(name){
  const result=await request({op:"preview",name});
  const p=panel(main,name);main.prepend(p);
  if(result.builtin)note(p,"Built-in controller effect. Exact preview unavailable.");
  else draw(el(p,"canvas"),result.frame);
  if(result.motion)note(p,"Static pattern only. Motion requires physical verification.");
}
function library(){
  const filter=field(main,"Find presets","","search"), grid=el(main,"div","","grid");
  for(const [name,id] of identities()){
    const p=panel(grid,name);el(p,"small","Local · "+(state.owners[id]||"Household"));
    const r=row(p);
    btn(r,"Preview",()=>show(name));
    btn(r,state.favorites.includes(id)?"★ Favorite":"☆ Favorite",()=>send("favorite",{identity:id}));
    if(controls())btn(r,"Activate",()=>activate(id),"accent");
    btn(r,"Duplicate",()=>{const n=prompt("New name");if(n)return send("create",{source:name,name:n});});
    if(state.admin||state.owners[id]===state.user){
      btn(r,"Edit",()=>{render("Create");main.replaceChildren();designer(name);});
      btn(r,"Delete",()=>confirm("Delete "+name+"?")&&send("delete",{source:name,name,confirm:name}),"danger");
    }
  }
  for(const item of state.native){
    const p=panel(grid,item.name);el(p,"small","Controller · "+item.id);
    if(item.local)btn(p,"Save local copy",()=>{const n=prompt("Local name",item.name);if(n)return send("create",{native:item.scheduleID,name:n});});
    else note(p,"Original retained. Unsupported or incomplete definition.");
    if(item.playable&&controls())btn(p,"Activate",()=>activate(item.scheduleID));
  }
  filter.oninput=()=>{for(const p of grid.children)p.hidden=!p.textContent.toLowerCase().includes(filter.value.toLowerCase());};
}
function designer(source){
  const saved=source&&state.designs[state.record.identities[source]], old=source&&doc().presets[source];
  const p=panel(main,source?"Edit "+source:"Design your lights");
  const name=field(p,"Preset name",source||"");
  const modeNames=["Static","Chase forward","Chase backward","Middle out","Outside in","Stars","Breath","Comet forward","Comet backward","Comet out","Comet in","Wave forward","Wave backward","Wave out","Wave in","Strobe ⚠","Solid fade"];
  const r=row(p);
  const mode=select(r,"Movement",modeNames.map((n,i)=>[i,n]),saved?.mode??old?.Mode??0);
  const speed=field(r,"Speed",saved?.speed??old?.Speed??64,"number");
  const brightness=field(r,"Brightness",saved?.brightness??old?.Brightness??128,"number");
  const op=source?"edit":"create";
  if(old&&!saved){
    note(p,"Imported design. Original color runs retained. Built-in and layered patterns have limited editing.");
    if(old.Type==="Builtin"){mode.replaceChildren();el(mode,"option","Built-in "+old.Mode).value=old.Mode;}
    btn(p,"Save existing colors",()=>send(op,{source,name:name.value,mode:+mode.value,speed:+speed.value,brightness:+brightness.value},"Presets"));
    return;
  }
  const scope=select(p,"Coverage",[["whole","Whole House"],["areas","Custom Areas"]],saved&&!saved.whole?"areas":"whole");
  const areas=el(p,"div"), blocks=[];
  function add(area){
    const group=panel(areas,"Color sequence"), chips=el(group,"div","","chips"), steps=el(group,"div");
    const checks=zones().map((z,i)=>field(chips,z.name,area?.groups.includes(i),"checkbox"));
    function step(rgb="#ff4433",count=3){
      const s=row(steps);field(s,"Color",rgb,"color");field(s,"Bulbs",count,"number");
      btn(s,"Remove",()=>{s.remove();update();});
    }
    if(area)area.steps.forEach(x=>step(x.color,x.count));else step();
    btn(group,"Add color",()=>{step("#ffffff");update();});
    const remove=btn(group,"Remove group",()=>{group.remove();update();});
    blocks.push({group,chips,remove,read:()=>({groups:checks.flatMap((c,i)=>c.checked?[i]:[]),
      steps:[...steps.children].map(x=>{const [a,b]=x.querySelectorAll("input");return {color:a.value,count:+b.value};})})});
  }
  if(saved)saved.areas.forEach(add);else add();
  const more=btn(p,"Add group",()=>{add();update();});
  const info=note(p,""), canvas=el(p,"canvas"),status=note(p,"");
  function draft(){
    const whole=scope.value==="whole";
    return {whole,mode:+mode.value,speed:+speed.value,brightness:+brightness.value,
      areas:blocks.filter(x=>x.group.isConnected).slice(0,whole?1:undefined).map(x=>x.read())};
  }
  let last,playing=false;
  function update(){
    const d=draft(), id=++previewId;
    more.hidden=d.whole;
    blocks.filter(x=>x.group.isConnected).forEach((x,i)=>{
      x.group.hidden=d.whole&&i>0;x.chips.hidden=d.whole;x.remove.hidden=d.whole;
    });
    info.textContent=d.whole?"Repeats across all installed bulbs.":"Unselected areas are dark. Sequences restart at each range. Shared movement, speed and brightness.";
    clearInterval(timer);last=null;canvas.hidden=true;status.textContent="Checking layout…";
    request({op:"preview",draft:d}).then(data=>{
      if(id!==previewId)return;
      last=data;canvas.hidden=false;draw(canvas,data.frame);
      status.textContent=data.frame.length+" bulbs · "+data.segments+" / 30 segments · "+
        (data.compatible?"Fits controller segment budget":"Preview only. Simplify the color pattern.")+
        (d.mode?" · Motion sketch only, not firmware playback":"");
      let offset=0;
      if(playing&&d.mode&&d.mode!==15)timer=setInterval(()=>draw(canvas,data.frame,zones(),++offset),Math.max(70,360-d.speed));
    }).catch(()=>{if(id===previewId)status.textContent="Check colors, distinct areas, counts (1–60) and levels (0–255).";});
  }
  p.oninput=update;
  const actions=row(p);
  const play=btn(actions,"Play sketch",()=>{playing=!playing;play.textContent=playing?"Pause":"Play sketch";update();});
  play.hidden=true;
  function sync(){play.hidden=!+mode.value||+mode.value===15;}
  mode.onchange=sync;sync();
  btn(actions,"Save preset",()=>{
    if(!last?.compatible)throw Error("Wait for a valid preview under the segment limit.");
    return send(op,{source,name:name.value,draft:draft()},"Presets");
  },"accent");
  if(source)btn(actions,"Save variation",()=>send("create",{name:name.value,draft:draft()},"Presets"));
  update();
}
function schedules(){
  const p=panel(main,state.plan.zone);next(p);
  note(p,"App schedules only. Native controller timers stay separate. Higher priority wins.");
  const rules=state.plan.rules;
  const save=updated=>send("plan",{plan:{zone:state.plan.zone,owner:"dashboard",rules:updated}});
  for(const [index,rule] of rules.entries()){
    const a=panel(main,title(rule.identity)+" · "+rule.start+" – "+rule.end);
    note(a,rule.days.map(i=>["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][i]).join(" ")+" · Priority "+(rule.priority||0)+" "+(rule.first||"")+" "+(rule.last||""));
    const r=row(a);
    btn(r,rule.enabled?"Disable":"Enable",()=>confirm("Change this schedule?")&&send("toggle",{index,enabled:!rule.enabled}));
    if(state.admin){
      btn(r,"Edit",()=>edit(index,rule));btn(r,"Delete",()=>confirm("Remove this window?")&&save(rules.filter((_,i)=>i!==index)));
    }
  }
  if(!state.admin)return;
  const actions=row(p);
  btn(actions,"Add window",()=>edit(-1,{}));
  if(state.authority)btn(actions,"Pause automation",()=>confirm("Pause including scheduled Off?")&&send("pause"));
  else if(controls()&&state.plan.owner==="dashboard")btn(actions,"Approve automatic scheduling",()=>confirm("Assume persistent scheduling authority, including after restart?")&&send("approve",{confirm:true}));
  const editor=el(main,"div");
  function edit(index,rule){
    editor.replaceChildren();
    const a=panel(editor,"Schedule window");
    const choices=[...identities().map(([n,id])=>[id,n]),...state.native.filter(x=>x.playable).map(x=>[x.scheduleID,"Controller · "+x.name]),["off","Off"]];
    const preset=select(a,"Action",choices,rule.identity);
    const r=row(a),start=field(r,"From",rule.start||"17:00","time"),end=field(r,"Until",rule.end||"23:00","time");
    const chips=el(a,"div","","chips");
    const days=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map((n,i)=>field(chips,n,!rule.days||rule.days.includes(i),"checkbox"));
    const dates=row(a),first=field(dates,"First date",rule.first,"date"),last=field(dates,"Last date",rule.last,"date");
    const annual=field(a,"Repeat annually",rule.annual,"checkbox");
    const priority=field(a,"Priority (0–99)",rule.priority||0,"number");
    const enabled=field(a,"Enabled",rule.enabled??true,"checkbox");
    btn(a,"Save window",()=>{
      const next={...rule,start:start.value,end:end.value,identity:preset.value,days:days.flatMap((v,i)=>v.checked?[i]:[]),
        enabled:enabled.checked,priority:+priority.value,first:first.value,last:last.value,annual:annual.checked};
      if(next.identity!==rule.identity)delete next.brightness;
      const updated=rules.slice();updated[index<0?updated.length:index]=next;
      return save(updated);
    },"accent");
    a.scrollIntoView();
  }
}
function settings(){
  const a=panel(main,"House preview");
  note(a,"Optional photo stays on this device for this session. Map at least two points per area.");
  const upload=field(a,"House photograph","","file");upload.accept="image/jpeg,image/png,image/webp";
  upload.onchange=async()=>{
    const file=upload.files[0];if(!file||file.size>12000000){error("Choose an image under 12 MB.");return;}
    photo=await createImageBitmap(file);render("Settings");
  };
  if(photo)btn(a,"Return to strip",()=>{photo=null;render("Settings");});
  if(!state.admin)return;
  const map=structuredClone(zones());
  const area=select(a,"Area",map.map((z,i)=>[i,z.name]));
  const label=field(a,"Area name",map[0].name);
  area.onchange=()=>label.value=map[+area.value].name;
  label.oninput=()=>map[+area.value].name=label.value;
  if(photo){
    const canvas=el(a,"canvas"), redraw=()=>draw(canvas,Array(size()).fill(0xffce60),map);
    redraw();canvas.onclick=e=>{
      const box=canvas.getBoundingClientRect();
      map[+area.value].points.push([Math.round(10000*e.offsetX/box.width),Math.round(10000*e.offsetY/box.height)]);redraw();
    };
    btn(a,"Undo point",()=>{map[+area.value].points.pop();redraw();});
  }
  btn(a,"Save mapping",()=>send("groups",{groups:map}));
  const c=panel(main,"Controller");
  if(state.mode!=="practice"&&!state.pin){
    note(c,"Enroll credentials privately on the host, then select your controller.");
    btn(c,"Find controllers",()=>send("discover"));
    for(const d of state.devices)btn(c,d.name+" · "+d.key.slice(-8),()=>confirm("Approve this controller and wiring?")&&send("select",{pin:d.key,confirm:true}));
  }
  if(state.pin)btn(c,"Review state",()=>send("review"));
  if(state.pending)btn(c,"Reconcile",()=>confirm("Accept reviewed playback and leave scheduling paused?")&&send("reconcile",{confirm:true}));
  const u=panel(main,"Household");
  for(const name of state.accounts)if(name!==state.user)btn(u,"Disable "+name,()=>confirm("Disable this account?")&&send("disable",{name}));
  const username=field(u,"New username"),password=field(u,"Password · 14+ characters","","password"),admin=field(u,"Administrator",false,"checkbox");
  btn(u,"Add member",()=>send("user",{name:username.value,password:password.value,admin:admin.checked}));
  const log=panel(main,"Recent activity");
  for(const [when,message] of state.history)note(log,new Date(when).toLocaleString()+" · "+message);
}
request({op:"state"}).then(data=>{[state,csrf]=data;render("Home");}).catch(()=>{});
