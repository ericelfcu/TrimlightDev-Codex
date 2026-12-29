"use strict";
const $=q=>document.querySelector(q), main=$("main"), nav=$("nav");
let cleanup=[], photoIndex=0, selected="", areaIndex=0, priorUser, prevAreas=new Map();
function registerCleanup(fn){cleanup.push(fn);}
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
  if(!res.ok){const problem=await res.json().catch(()=>null);if(problem?.error)throw Error(problem.error);}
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
    const previous=state;
    [state,csrf]=data;
    if(!previous || previous.user!==state.user || op==="state" || op==="settings.areas" ||
       op==="settings.photo" || op==="settings.movePhoto" || op==="settings.removePhoto" ||
       JSON.stringify(previous.photos)!==JSON.stringify(state.photos)){
      thumbnails.clear();
      if(!previous || previous.user!==state.user)photoIndex=0;
      if(op==="settings.photo")photoIndex=body.index??state.photos.length-1;
      if(op==="settings.movePhoto")photoIndex=body.target;
      await loadPhoto(photoIndex);
    }
    if(previous?.user!==state.user){selected="";areaIndex=0;prevAreas.clear();}
    if(op==="activate"&&body.identity&&body.identity!=="off")selected=body.identity;
    if(op==="activate"&&body.zone!==undefined)prevAreas.set(body.zone,{index:body.zone,color:body.color,level:body.level});
    render(destination);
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
const previewOnly=id=>state.cards[id]?.reason||state.simulationOnly[id];
const liveReady=()=>state.liveAccess&&state.verified&&state.ready&&!state.pending&&!state.conflict;
const controls=()=>state.mode==="practice"?state.ready&&!state.pending&&!state.conflict:liveReady()&&(state.production||state.playback?.mode===1)&&!!state.playback&&!state.playback.unknown;
function livePanel(p){
  if(state.mode==="practice")return;
  if(!state.admin&&!state.liveAccess){note(p,"Ask an administrator to allow live lighting in Household members.");return;}
  const c=state.controller;
  if(!c){
    if(!state.pending)note(p,state.admin?"Open Settings → Controller and automation safety to select and review your lights.":
      state.ready?"Ask an administrator to verify the controller and layout.":"Choose Review controller to check the approved lights.");
    return;
  }
  if(state.production){
    const actions=row(p);
    note(p,state.connection);
    if(liveReady()){
      if(state.playback.mode!==0)btn(actions,"Turn off",()=>send("switch",{target:0,confirm:true},"Home"),"danger");
      else btn(actions,"Turn on",()=>send("switch",{target:1,confirm:true},"Home"),"accent");
      if(state.admin&&state.automatic)btn(actions,"Resume Schedule",()=>send("resumeNow",{confirm:true,identity:state.currentRule},"Home"));
    }
    return;
  }
  if(state.admin)note(p,c.name+" · "+state.pin.slice(-8)+" · "+c.firmware);
  if(c.daily!==null)note(p,c.daily+" enabled daily rules · "+c.calendar+" calendar entries."+
    (state.authority?" Manual changes last until the next scheduled action.":" Manual and Off can interrupt native timers. Return to Native Timer when finished."));
  if(!state.verified&&!state.conflict)note(p,"Verify the controller and bulb layout in Settings.");
  if(!liveReady())return;
  const mode=state.playback.mode, actions=row(p);
  for(const [target,label,warning] of [
    [1,"Switch to Manual","The previous lighting may turn on immediately. Native timer playback can stop. Choose your preset separately afterward."],
    [0,"Turn off","This can interrupt native timers until you return to Native Timer."],
    [2,"Return to Native Timer","Native rules may immediately switch the lights on or off."]]){
    if(target!==mode&&!(target===2&&(state.authority||state.modeScheduling||state.nativeBlocked||state.ownership==="Transition Pending"&&!state.admin)))btn(actions,label,()=>{
      if(confirm(label+" on "+c.name+"? "+warning+" No saved rules will be edited."))return send("switch",{target,confirm:true},"Home");
    },target===0?"danger":"");
  }
  if(state.piScheduler&&state.authority&&state.admin&&!state.trial){
    btn(actions,"Resume Schedule",()=>{
      const name=state.currentRule==="off"?"turn the lights off":"activate "+title(state.currentRule)+" in Manual mode";
      if(confirm("Resume the current schedule and "+name+" now?"))return send("resumeNow",{confirm:true,identity:state.currentRule});
    });
    note(p,"Pause Pi automation in Schedules before returning to Native Timer.");
  }
  if(mode===0)note(p,"Turn on with Switch to Manual. The last pattern may appear.");
  if(mode===2)note(p,"Switch to Manual before applying an effect.");
}
function activate(identity,brightness){
  const t=state.mode==="practice"?"Practice":"Change physical lights";
  if(state.production||state.mode==="practice"||confirm(t+" · "+title(identity)+(brightness===undefined?"":" at brightness "+brightness)+"?"))
    return send("activate",{identity,brightness:state.production?undefined:brightness,confirm:true},"Home");
}
function render(target){
  for(const dispose of cleanup.splice(0))dispose();
  error("");document.documentElement.dataset.theme=state.preferences.theme;
  page=target;previewId++;clearInterval(timer);main.replaceChildren();nav.replaceChildren();
  $("#logout").hidden=false;
  $("#mode").textContent=({practice:"Practice · simulated lights",observe:"LIVE · read only",control:"LIVE · physical lights"})[state.mode]+" · "+state.user;
  if(!state.record){if(state.admin)setup();else note(main,"Ask an administrator to complete setup.");return;}
  const views={Home:home,Presets:library,Create:designer,Schedules:schedules,Settings:settings};
  for(const name of Object.keys(views))btn(nav,name,()=>render(name)).setAttribute("aria-current",String(name===page));
  if(state.production){
    if(state.scheduler?.health==="Missed action")note(main,"Scheduled start missed. Select a preset to turn on now. The next scheduled change remains authorized.");
    else if(state.scheduler?.health==="Worker heartbeat missing")note(main,"Schedule worker not responding. Check lights and Pi service.");
    else if(state.scheduler?.health==="Controller unavailable")note(main,"Controller unavailable · reconnecting automatically. Check the lights.");
    else if(state.scheduler?.health==="Scheduled action delayed")note(main,"Scheduled action delayed · the Pi will check again before changing the lights.");
    else if(state.scheduler?.health==="Recovering"||state.connection==="Recovering")note(main,"Automatically recovering · checking the lights. Do not repeat the command.");
    else if(state.scheduleFault?.includes("Off"))note(main,"Scheduled Off unconfirmed. Check the lights now and review in Settings.");
    else if(state.pending||state.scheduleFault)note(main,state.admin?"Action required · check lights and review in Settings.":"Administrator action required.");
    else if(state.connection!=="Connected")note(main,state.connection+" · check actual lighting.");
  }else{
  if(state.held)note(main,state.held);
  if(state.trial)note(main,"Supervised test only · Off due "+formatTime(new Date(state.trial.stop*1000).toISOString())+". Stay present. Restart or pause cancels automatic Off.");
  if(state.scheduleFault&&state.scheduleFault!==state.held)note(main,state.scheduleFault);
  if(state.nativeBlocked&&!state.authority)note(main,"Native timer transition incomplete. Administrator review in Schedules required.");
  if(state.mode!=="practice"&&state.pending)note(main,"Outcome uncertain. Do not repeat. Review state, check the lights and reconcile in Settings.");
  if(state.mode!=="practice"&&state.ready&&!state.pending)note(main,"Controller readback only. Confirm the lights visually.");
  if(state.pending)note(main,"Unconfirmed operation. Ask an administrator to review.");
  }
  el(main,"h1",target);views[target]();
}
function setup(){
  setupImport(main);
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
function draw(canvas,frame,map=zones(),offset=0,backdrop=photo){
  const cols=32, ctx=canvas.getContext("2d");
  const ratio=backdrop?Math.max(backdrop.width,backdrop.height)/800:1;
  canvas.width=backdrop?Math.max(1,Math.round(backdrop.width/ratio)):800;
  canvas.height=backdrop?Math.max(1,Math.round(backdrop.height/ratio)):Math.ceil(frame.length/cols)*25+12;
  if(backdrop)ctx.drawImage(backdrop,0,0,canvas.width,canvas.height);
  const dot=(x,y,i)=>{
    ctx.beginPath();ctx.arc(x,y,backdrop?3:8,0,2*Math.PI);
    ctx.fillStyle="#"+(frame[(i+offset)%frame.length]||0).toString(16).padStart(6,"0");
    ctx.fill();ctx.strokeStyle="#73839a";ctx.stroke();
  };
  if(!backdrop){frame.forEach((_,i)=>dot(i%cols*25+13,Math.floor(i/cols)*25+15,i));return;}
  mappedBulbs(map,backdrop,(x,y,i)=>dot(x*canvas.width,y*canvas.height,i));
}
function mappedBulbs(map,backdrop,visit){
  for(const group of map){
    const pts=backdrop.points?.[map.indexOf(group)]||group.points||[];
    if(!pts.length)continue;
    const bulbs=group.ranges.flatMap(([a,b])=>Array.from({length:b-a+1},(_,i)=>i+a-1));
    bulbs.forEach((bulb,i)=>{
      const t=i*(pts.length-1)/Math.max(1,bulbs.length-1), a=Math.floor(t),b=Math.min(a+1,pts.length-1);
      const at=k=>(pts[a][k]+(pts[b][k]-pts[a][k])*(t-a))/10000;
      visit(at(0),at(1),bulb);
    });
  }
}
const motions=["Static","Chase forward","Chase backward","Middle out","Outside in","Stars","Breath","Comet forward","Comet backward","Comet out","Comet in","Wave forward","Wave backward","Wave out","Wave in","Strobe","Solid fade"];
const hex=n=>"#"+(n||0).toString(16).padStart(6,"0");
const percent=x=>Math.round(x/2.55)+"%";
function formatTime(iso){
  const fmt=new Intl.DateTimeFormat("en-US",{timeZone:state.plan.zone,weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",hour12:true});
  return fmt.format(new Date(iso));
}
function rangeField(p,label,v,max=255){
  const input=field(p,label,v,"range");input.max=max;input.value=v;
  const out=el(input.parentElement,"output");
  const sync=()=>out.textContent=Math.round(100*input.value/max)+"%";
  input.addEventListener("input",sync);sync();return input;
}
function colorPicker(p,label,value,onChange=()=>{}){
  const box=el(p,"div","","picker"), swatches=el(box,"div","","palette");
  const input=field(box,label,value);input.maxLength=7;input.pattern="#[0-9A-Fa-f]{6}";
  const details=el(box,"details");el(details,"summary","RGB & saved colors");
  const rgb=row(details), channels=["Red","Green","Blue"].map(ch=>field(rgb,ch,0,"number"));
  const prefs=state.preferences;
  const palette=["#ff0000","#ff8000","#ffe100","#00ff00","#00ccff","#0000ff","#9900ff","#ff4599","#ffffff","#000000"];
  const saved=el(details,"div","","palette");
  function swatch(parent,c){
    const b=btn(parent,"",()=>{input.value=c;input.dispatchEvent(new Event("input",{bubbles:true}));});
    b.title=c;b.setAttribute("aria-label","Use "+c);
    const cv=el(b,"canvas");cv.width=cv.height=36;
    const ctx=cv.getContext("2d");ctx.fillStyle=c;ctx.fillRect(0,0,36,36);
  }
  palette.forEach(c=>swatch(swatches,c));
  btn(box,"Black / Off",()=>{input.value="#000000";input.dispatchEvent(new Event("input",{bubbles:true}));});
  function updateSaved(){
    saved.replaceChildren();
    for(const c of new Set([...prefs.colors,...prefs.recent]))swatch(saved,c);
  }
  function sync(){
    if(!/^#[0-9a-f]{6}$/i.test(input.value)){input.setCustomValidity("Use # and six hexadecimal digits");return;}
    input.setCustomValidity("");
    channels.forEach((v,i)=>v.value=parseInt(input.value.slice(1+i*2,3+i*2),16));
    for(const b of box.querySelectorAll("button[title]"))b.setAttribute("aria-pressed",String(b.title===input.value.toLowerCase()));
  }
  channels.forEach(v=>{v.min=0;v.max=255;v.oninput=()=>{
    if(channels.every(c=>c.value!==""&&c.validity.valid)){
      input.value="#"+channels.map(c=>(+c.value).toString(16).padStart(2,"0")).join("");
      input.dispatchEvent(new Event("input",{bubbles:true}));
    }
  };});
  input.addEventListener("input",()=>{sync();onChange(input.value);});
  btn(details,"Save or remove color",async()=>{
    if(!input.reportValidity())return;
    const c=input.value.toLowerCase();
    const colors=prefs.colors.includes(c)?prefs.colors.filter(x=>x!==c):[c,...prefs.colors].slice(0,16);
    const [fresh]=await request({op:"settings.colors",colors});
    prefs.colors=colors;state.revision=fresh.revision;updateSaved();sync();
  });
  updateSaved();sync();return input;
}
function scaleColor(c,b){
  return [16,8,0].reduce((v,k)=>v+(Math.floor(((c>>k)&255)*b/255)<<k),0);
}
function animate(canvas,data,speed,brightness){
  const base=data.baseFrame||data.frame;
  const level=data.baseFrame?(brightness??data.brightness??255):255;
  const tracks=data.tracks?.length?data.tracks:[{start:1,end:base.length,mode:data.motion??0,speed:speed??data.speed??64}];
  let n=0;
  function paint(){
    const frame=base.map(c=>scaleColor(c,level));
    for(const t of tracks){
      const len=t.end-t.start+1, tick=n*(.1+(t.speed??64)/95)*(data.tracks?.length?(1+speed)/(1+data.speed):1), m=t.mode;
      if(!m||m===15)continue;
      for(let j=0;j<len;j++){
        const i=t.start-1+j, distance=Math.abs(j-len/2);
        const sign=[2,4,8,10,12,14].includes(m)?-1:1;
        const path=[3,4,9,10,13,14].includes(m)?distance:j;
        let k=(Math.floor(path-sign*tick)%len+len)%len;
        let c=base[t.start-1+k], intensity=1;
        if(m===5){c=base[i];intensity=(Math.sin(j*394.73+tick)>0.8)?1:.18;}
        if(m===6||m===16){c=m===6?base[i]:base[t.start-1+Math.floor(tick/6)%len];intensity=.55+.45*Math.cos(tick/2);}
        if(m>=7&&m<=10)intensity=Math.exp(-k/6);
        if(m>=11&&m<=14)intensity=.6+.4*Math.sin(k/3);
        frame[i]=scaleColor(c,level*intensity);
      }
    }
    draw(canvas,frame);n++;
  }
  paint();
  if(!tracks.some(t=>t.mode&&t.mode!==15))return ()=>{};
  const id=setInterval(()=>{if(!canvas.isConnected)clearInterval(id);else paint();},90);
  const stop=()=>clearInterval(id);registerCleanup(stop);return stop;
}
function thumbnail(p,name){
  const card=state.cards[state.record.identities[name]];
  if(!card?.colors.length)return;
  const cv=el(p,"canvas","","thumb");cv.width=480;cv.height=42;
  const ctx=cv.getContext("2d");
  for(let i=0;i<24;i++){
    ctx.fillStyle=hex(card.colors[i%card.colors.length]);ctx.beginPath();ctx.arc(i*20+10,21,6,0,Math.PI*2);
    ctx.shadowBlur=10;ctx.shadowColor=ctx.fillStyle;ctx.fill();
  }
  cv.setAttribute("aria-label",name+" · pattern sample");
  return cv;
}
function boundaries(parent){
  const details=el(parent,"details");el(details,"summary","Bulb ranges · "+size()+" lights");
  for(const z of doc().zones)note(details,z.Name+" · "+z.Start+"–"+z.End+" ("+z.Count+")");
}
function photoChoice(p,redraw){
  if(!state.photos.length)return;
  const choice=select(p,"View",[[-1,"LED strip"],...state.photos.map((x,i)=>[i,x.name])],photo?photoIndex:-1);
  const choose=async index=>{
    await loadPhoto(index);choice.value=photoIndex;redraw();
    strip.querySelectorAll("button").forEach((b,i)=>b.classList.toggle("accent",i===photoIndex));
  };
  const strip=el(p,"div");
  gallery(strip,choose);
  choice.onchange=()=>choose(+choice.value);
}
function areaControl(p,a){
  const box=el(p,"details");el(box,"summary","Individual areas");
  const layout=doc().zones.slice().sort((x,y)=>x.Zone-y.Zone);
  if(!layout[areaIndex])areaIndex=0;
  const z=select(box,"Area",layout.map((x,i)=>[i,x.Name+" · "+x.Start+"–"+x.End]),areaIndex);
  const form=el(box,"div");
  function populate(){
    form.replaceChildren();areaIndex=+z.value;
    const zone=layout[areaIndex],frame=lightingFrame(a).slice(zone.Start-1,zone.End);
    const uniform=frame.every(c=>c===frame[0]);
    const prevArea=prevAreas.get(areaIndex);
    const last=prevArea?.index===areaIndex&&uniform&&scaleColor(parseInt(prevArea.color.slice(1),16),prevArea.level)===frame[0]?prevArea:null;
    note(form,uniform?(frame[0]?"Current color "+hex(frame[0]):"Currently off"):"Mixed pattern · only this range will change.");
    const c=colorPicker(form,"Area color",last?.color||hex(frame[0]??0xffffff));
    const level=rangeField(form,"Area brightness",last?.level??255);
    if(state.mode==="control"){
      level.value=255;
      level.parentElement.hidden=true;
      note(form,"Static patterns at 100% global brightness only. Other bulbs must fit unchanged.");
    }
    const sw=el(form,"canvas","","thumb");sw.width=300;sw.height=16;
    function paint(){
      const ctx=sw.getContext("2d");ctx.fillStyle=hex(scaleColor(parseInt(c.value.slice(1),16),+level.value));ctx.fillRect(0,0,300,16);
    }
    c.addEventListener("input",paint);level.addEventListener("input",paint);paint();
    btn(form,"Apply area color",async()=>{
      if(!c.reportValidity())return;
      if(!state.production&&state.mode!=="practice"&&!confirm("Change the physical lights in "+zone.Name+"?"))return;
      await send("activate",{zone:areaIndex,level:+level.value,color:c.value,confirm:true},"Home");
      const section=main.querySelector("details.area");if(section)section.open=true;
    },"accent");
  }
  box.className="area";z.onchange=populate;populate();
}
function lightingFrame(a){
  const f=[],fx=a?.effect;
  if(fx?.category===1)for(const x of fx.pixels)f.push(...Array(x.count).fill(x.disable?0:scaleColor(x.color,fx.brightness)));
  return Array.from({length:size()},(_,i)=>f[i%f.length]||0);
}
function patternView(parent,effect,name){
  if(effect?.category!==1||!effect.pixels?.length){
    note(parent,"Preview unavailable · the controller supplies no reproducible color pattern.");
    return;
  }
  const cv=el(parent,"canvas");
  cv.setAttribute("aria-label",name+" · pattern preview");
  const baseFrame=lightingFrame({effect:{...effect,brightness:255}});
  const motion=effect.mode;
  animate(cv,{baseFrame,motion:matchMedia("(prefers-reduced-motion: reduce)").matches?0:motion,
    speed:effect.speed,brightness:effect.brightness});
  note(parent,(motions[motion]||"Unknown movement")+" · "+percent(effect.brightness)+" brightness"+
    (motion?" · speed "+effect.speed+" · illustrative motion":""));
}

// Render the same validated bulb frame on each mapped view. Keep the main
// preview and mapping editor independent of the image used for each tile.
function houseViews(parent){
  const mapped=state.photos.map((p,i)=>({...p,index:i})).filter(p=>p.mapped.length);
  if(!mapped.length)return ()=>{};
  const box=el(parent,"details");
  el(box,"summary","House views · combined still");
  const selectView=select(box,"Photograph",[["auto","Best match"],["all","All mapped photographs"],
    ...mapped.map(p=>[p.index,p.name])],"auto");
  selectView.setAttribute("aria-label","Photograph");
  const grid=el(box,"div","","houseViews");
  const cache=new Map();
  async function view(i){
    const image=await readImage(i);
    const cv=document.createElement("canvas");
    const factor=Math.min(1,800/Math.max(image.width,image.height));
    cv.width=Math.max(1,Math.round(image.width*factor));
    cv.height=Math.max(1,Math.round(image.height*factor));
    cv.getContext("2d").drawImage(image,0,0,cv.width,cv.height);
    cv.points=image.points;
    return cv;
  }
  let frame, ids=[], generation=0, available;
  async function paint(){
    const id=++generation;
    if(!frame||!box.open||!box.isConnected)return;
    const score=p=>p.mapped.filter(i=>ids.includes(i)).length;
    const best=mapped.reduce((a,b)=>score(a)>=score(b)?a:b);
    grid.replaceChildren();
    if(selectView.value==="auto"&&ids.length&&!score(best)){
      note(grid,"No photograph maps the selected areas.");return;
    }
    const targets=selectView.value==="all"?mapped:selectView.value==="auto"?[best]:
      mapped.filter(p=>p.index===+selectView.value);
    for(const item of targets){
      if(id!==generation||!box.isConnected)return;
      const tile=el(grid,"div");
      el(tile,"strong",item.name);
      try{
        if(!cache.has(item.index))cache.set(item.index,view(item.index));
        const image=await cache.get(item.index);
        if(id!==generation||!box.isConnected)return;
        const canvas=el(tile,"canvas");canvas.setAttribute("aria-label",item.name+" lighting");
        draw(canvas,frame,zones(),0,image);

      }catch{note(tile,"Photograph unavailable. Refresh and try again.");}
    }
  }
  selectView.onchange=paint;
  box.ontoggle=paint;
  return (data,focus)=>{
    frame=data.frame;ids=focus;
    if(available===undefined){available=true;box.open=true;}
    else paint();
  };
}

function alternatives(parent,result,accept){
  parent.replaceChildren();
  if(!result.alternatives?.length)return;
  note(parent,"Optional changes · preview a different design. Your original stays unchanged.");
  for(const option of result.alternatives){
    const box=el(parent,"details");
    el(box,"summary",option.label+" · "+option.segments+" / 30");
    const cv=el(box,"canvas");
    draw(cv,option.frame,zones(),0,null);
    note(box,"Starting frame · "+option.draft.areas.map(a=>a.steps.map(s=>s.color+" × "+s.count).join(", ")).join(" / "));
    btn(box,"Use this variation in Create",()=>accept(option.draft));
  }
}

function openVariation(draft){
  render("Create");main.replaceChildren();designer(null,draft);
}

function liveAreas(parent,fx){
  const box=el(parent,"details","","area");el(box,"summary",fx?"Individual areas":"Group lighting from Off");
  if(!fx)note(box,"Applying switches to Manual. Unselected areas start dark at full global brightness.");
  const groups=zones(), choices=el(box,"div","","areaChoices");
  const checks=groups.map(g=>field(choices,g.name,false,"checkbox"));
  const picks=row(box);
  for(const item of state.shortcuts||[])btn(picks,item.name,()=>{
    item.groups.forEach(i=>checks[i].checked=true);dirty();
  });
  btn(picks,"Clear selection",()=>{checks.forEach(c=>c.checked=false);redraw();});
  const sequence=el(box,"div"), steps=[];
  const movement=select(box,"Shared movement",motions.map((name,i)=>[i,name]),fx?.mode??0);
  note(box,"Each range repeats the selected colors. Movement, speed and brightness apply to the whole house. Moving patterns can cross area boundaries.");
  const changes=structuredClone(state.areaChanges||{}), edits=el(box,"div");
  const display=el(box,"div"), message=note(box,"");
  message.setAttribute("role","status");
  let serial=0, delay, stop=()=>{};
  const body=()=>({movement:+movement.value,areas:changes});
  let focus=[];
  const stage=btn(box,"Set selected areas",()=>{
    const pattern=steps.map(x=>({color:x.color.value,count:+x.count.value}));
    if(!checks.some(c=>c.checked))throw Error("Select at least one area.");
    if(!pattern.length||steps.some(x=>!x.count.reportValidity()))throw Error("Use 1–60 bulbs per color.");
    focus=checks.flatMap((c,i)=>c.checked?[i]:[]);
    checks.forEach((c,i)=>{if(c.checked)changes[i]=pattern;c.checked=false;});
    redraw();
  });
  const actions=row(box);
  const apply=btn(actions,"Apply combined lighting",async()=>{
    await send("areaApply",{...body(),confirm:true},"Home");
    const area=main.querySelector("details.area");if(area)area.open=true;
  },"accent");
  const save=btn(actions,"Save combined preset",()=>{
    const name=prompt("Name for the new personal preset");
    if(name)return send("areaSave",{...body(),name},"Presets");
  });
  btn(actions,"Reset all areas",()=>{
    focus=[];for(const k of Object.keys(changes))delete changes[k];
    checks.forEach(c=>c.checked=false);redraw();
  });
  const input=row(sequence);
  function add(value){
    if(steps.length>=30)throw Error("Use up to 30 colors.");
    const line=row(input), color=field(line,"Color",value,"color"),count=field(line,"Bulbs",1,"number");
    count.min=1;count.max=60;count.required=true;
    const pair={color,count};steps.push(pair);
    btn(line,"Remove",()=>{steps.splice(steps.indexOf(pair),1);line.remove();dirty();});
    color.oninput=count.oninput=dirty;
  }
  add("#ffffff");
  btn(sequence,"Add color",()=>{add("#ff0000");dirty();});
  btn(sequence,"Add dark bulbs",()=>{add("#000000");dirty();});
  function dirty(){
    ++serial;clearTimeout(delay);stop();display.replaceChildren();apply.disabled=save.disabled=true;
    message.textContent="Choose areas and tap Set selected areas to update the preview.";
  }
  checks.forEach(c=>c.onchange=dirty);
  movement.onchange=()=>checks.some(c=>c.checked)?dirty():redraw();
  function redraw(){
    const n=++serial;stop();clearTimeout(delay);
    edits.replaceChildren();display.replaceChildren();
    for(const [id,values] of Object.entries(changes)){
      const line=row(edits);
      el(line,"strong",groups[+id].name);
      el(line,"small",values.map(x=>(x.color==="#000000"?"Dark":x.color)+" × "+x.count).join(" · "));
      btn(line,"Reset "+groups[+id].name,()=>{focus=[+id];delete changes[id];checks.forEach(c=>c.checked=false);redraw();});
    }
    apply.disabled=save.disabled=true;
    message.textContent="Checking combined lighting…";
    delay=setTimeout(async()=>{
      try{
        const data=await request({op:"areaPreview",...body()});
        if(n!==serial||!box.isConnected)return;
        const canvas=el(display,"canvas");canvas.setAttribute("aria-label","Combined lighting preview");
        const paint=()=>{stop();stop=animate(canvas,matchMedia("(prefers-reduced-motion: reduce)").matches?
          {...data,motion:0}:data,data.speed);};
        photoChoice(display,paint);paint();
        houseViews(display)(data,focus.length?focus:Object.keys(changes).map(Number));
        alternatives(el(display,"div"),data,openVariation);
        message.textContent=data.segments+" of 30 segments · "+(data.compatible?
          "Ready to apply. Scheduled changes replace these overrides.":
          "Preview only. "+data.reason+" Try static movement, a solid base or longer color runs. You can save this as a preview-only design.");
        apply.disabled=!data.compatible||(!fx&&!Object.keys(changes).length);save.disabled=false;
      }catch(err){if(n===serial)message.textContent=err.message;}
    },180);
  }
  box.ontoggle=()=>{if(box.open)redraw();else{++serial;stop();clearTimeout(delay);}};
  registerCleanup(()=>{++serial;clearTimeout(delay);stop();});
}

function quick(parent,a){
  const p=panel(parent,"Quick controls");
  const choices=[...identities().map(([name,id])=>[id,name]),
    ...state.native.filter(x=>x.playable).map(x=>[x.scheduleID,x.name+" · Controller "+x.id])];
  if(!choices.some(([id])=>id===selected))selected=state.activeIdentity||choices[0]?.[0];
  const choose=select(p,"Choose preset",choices,selected);
  const sample=el(p,"div");
  const apply=btn(p,"Activate preset",()=>activate(choose.value),"accent");
  let version=0;
  async function preview(){
    const id=choose.value, seq=++version;
    selected=id;
    sample.replaceChildren();
    apply.disabled=!id||!!previewOnly(id);
    if(!id)return;
    const native=state.native.find(x=>x.scheduleID===id);
    if(native)return patternView(sample,native.preview,native.name);
    if(previewOnly(id))note(sample,"Preview only · "+previewOnly(id));
    try{
      const result=await request({op:"preview",name:title(id)});
      if(seq!==version||!p.isConnected)return;
      if(result.builtin||!result.frame?.length)return note(sample,"Preview unavailable for this controller effect.");
      const cv=el(sample,"canvas");
      cv.setAttribute("aria-label","Selected pattern");
      animate(cv,matchMedia("(prefers-reduced-motion: reduce)").matches?{...result,motion:0,tracks:[]}:result,result.speed);
    }catch{if(seq===version)note(sample,"Preview unavailable. Refresh and try again.");}
  }
  choose.onchange=preview;preview();
  if(a.mode===1&&!a.personal&&!a.unknown){
    const fx=a.effect;
    el(p,"h3","Adjust current lights");
    note(p,"Changes are live. Saved presets stay unchanged.");
    const custom=fx.category===1;
    const move=custom?select(p,"Movement",motions.map((n,i)=>[i,n]),fx.mode):null;
    if(!custom)note(p,"Built-in movement is fixed. Select a custom pattern to change movement or speed.");
    const light=rangeField(p,"Brightness",fx.brightness);
    const speed=custom?rangeField(p,"Speed",fx.speed):null;
    const hint=note(p,"");
    function limits(){
      if(speed)speed.disabled=move.value==="0";
      hint.textContent=speed?.disabled?"Select movement to adjust speed.":"";
    }
    limits();
    const status=el(p,"small","");status.setAttribute("role","status");
    let pending=false, sending=false, timeout, disposed=false;
    registerCleanup(()=>{disposed=true;clearTimeout(timeout);});
    async function flush(){
      if(disposed||sending||!pending)return;
      if(busy){status.textContent="Wait for the current action.";delete p.dataset.adjusting;return;}
      sending=busy=true;
      try{
        while(pending&&!disposed){
          pending=false;
          const command={op:"activate",adjust:true,confirm:true,brightness:+light.value};
          if(move)command.movement=+move.value;
          if(speed&&!speed.disabled)command.speed=+speed.value;
          const [next,key]=await request(command);
          state=next;csrf=key;
          if(next.pending||next.conflict||!next.playback?.effect||next.connection==="Action required")break;
          if(pending)await new Promise(resolve=>setTimeout(resolve,350));
        }
        if(!disposed)render("Home");
      }catch(err){
        pending=false;status.textContent="Update unconfirmed. Refresh before changing lighting.";
        for(const input of [move,speed,light])if(input)input.disabled=true;
        error(err.message);
      }finally{busy=sending=false;}
    }
    function changed(){
      p.dataset.adjusting="yes";limits();pending=true;status.textContent="Updating lighting…";
      clearTimeout(timeout);timeout=setTimeout(flush,350);
    }
    for(const input of [move,speed,light])if(input)input.oninput=changed;
    btn(p,"Save as New Preset",()=>{
      if(pending||sending)throw Error("Wait for lighting to update.");
      const name=prompt("New personal preset name");
      if(name)return send("create",{playback:true,name,shared:false});
    });
  }else note(p,"Activate a preset to adjust its current lighting.");
  if(a.mode===1&&!a.personal&&!a.unknown&&a.effect?.category===1)liveAreas(p,a.effect);
  else if(a.mode===0){
    areaControl(p,a);
    if(state.production)liveAreas(p,null);
  }
  else note(p,"Turn off or select a static pattern before changing an individual area.");
}

function followHousehold(){
  let disposed=false,checking=false;
  const ready=()=>!disposed&&!busy&&!document.hidden&&!main.querySelector("details.area[open]")&&!main.querySelector("[data-adjusting]");
  const id=setInterval(async()=>{
    if(checking||!ready())return;
    checking=true;
    try{
      const {revision,heartbeat}=await request({op:"version"});
      if(!ready()||revision===state.revision&&(!state.scheduler||
         heartbeat===state.scheduler.heartbeat&&(!heartbeat||Date.now()-Date.parse(heartbeat)<125000)))return;
      const original=state;
      const [next,key]=await request({op:"state"});
      if(!ready()||original!==state)return;
      if(JSON.stringify(state.photos)!==JSON.stringify(next.photos))return;
      state=next;csrf=key;render("Home");
    }catch{if(ready())error("Dashboard unavailable. Check your connection.");}
    finally{checking=false;}
  },15000);
  registerCleanup(()=>{disposed=true;clearInterval(id);});
}
function home(){
  if(state.production)followHousehold();
  const a=state.playback, on=a?.mode===1, name=a?.personal?"Personal lighting":state.activeIdentity?title(state.activeIdentity):"Custom lighting";
  const top=el(main,"div","","dashboard"), p=panel(top,on?"Active · "+name:a?.mode===2?"Native Timer":a?.mode===0||state.mode==="practice"?"Lights off":"Review lighting");
  p.classList.add("hero");
  if(state.mode!=="practice"&&!state.production)el(p,"strong", (on?"Manual Control":a?.mode===2?"Timer":a?.mode===0?"Off":"Awaiting review")+
    " · "+({"Raspberry Pi":"Application Scheduling — Active","Paused":"Application Scheduling — Paused","Native Controller":"Native Controller Scheduling"}[state.ownership]||state.ownership)+(state.authority&&state.manual?" · Manual override":""));
  if(a?.unknown)note(p,"Manual · unknown effect. Only Off and Native Timer are available.");
  else if(!a?.personal){
  if(on)el(p,"small",percent(a.effect.brightness)+" brightness · "+(motions[a.effect.mode]||"Controller effect"));
  if(state.mode!=="practice"&&(!a||a.mode===2||a.effect?.category===0)){
    note(p,"Exact bulb output unavailable. Check the physical lights.");
  }else{
  const canvas=el(p,"canvas");
  const redraw=()=>draw(canvas,lightingFrame(a));redraw();photoChoice(p,redraw);
  }
  if(on&&a.effect.pixels?.length>30)note(p,"Simulation only · "+a.effect.pixels.length+" runs exceed the 30-segment limit. Select a solid area or shorten the pattern for physical use.");
  if(on&&(a.effect.mode||a.effect.tracks))note(p,"Static reference · motion is simulated in Preview.");
  }else note(p,"Personal pattern hidden. Choose another preset or turn off.");
  livePanel(p);
  const power=row(p);
  if(state.mode==="practice"&&controls()){
    if(on)btn(power,"Turn off",()=>activate("off"),"danger");
    else if(identities().length)btn(power,"Turn on",()=>activate(selected||identities()[0][1],state.preferences.brightness??undefined),"accent");
  }
  btn(power,state.mode==="practice"?"Refresh":"Refresh dashboard",()=>send("state"));
  if((state.admin&&state.pin)||(state.liveAccess&&!state.pending))btn(power,"Review controller",()=>send("review"));
  boundaries(p);
  if(!state.production&&on&&!a.personal&&!a.unknown&&state.mode==="control")note(p,"Manual · "+(a.effect.category===1?"Custom":"Built-in")+" "+a.effect.mode+" · speed "+a.effect.speed);
  if(on&&!a.personal&&state.mode==="practice")el(p,"small","Brightness "+a.effect.brightness+" / 255 · Mode "+a.effect.mode,"technical");
  const side=el(top,"div");
  if(controls()&&state.production)quick(side,a);
  else if(controls()){
    const options=panel(side,"Quick controls");
    if(identities().length){
      if(!identities().some(([,id])=>id===selected))selected=state.activeIdentity&&identities().some(([,id])=>id===state.activeIdentity)?state.activeIdentity:identities()[0][1];
      const choose=select(options,"Choose preset",identities().map(([n,id])=>[id,n]),selected);
      const use=field(options,"Override saved brightness",state.preferences.brightness!==null,"checkbox");
      const level=rangeField(options,"Preset brightness",state.preferences.brightness??255);
      const action=btn(options,"Apply Preset",()=>activate(choose.value,use.checked?+level.value:undefined),"accent");
      const warning=note(options,"");
      function sync(){
        level.parentElement.hidden=!use.checked;
        action.disabled=state.mode!=="practice"&&!!previewOnly(choose.value);
        warning.textContent=action.disabled?"Preview only · "+previewOnly(choose.value):"";
      }
      choose.onchange=()=>{selected=choose.value;sync();};use.onchange=sync;sync();
    }
    if(on&&!a.personal){
      if(state.mode==="control"&&a.effect.category===1&&a.effect.mode){
        const speed=rangeField(options,"Current speed",a.effect.speed);
        btn(options,"Apply speed",()=>confirm("Change physical animation speed?")&&send("activate",{adjust:true,speed:+speed.value,confirm:true}));
      }
      const b=rangeField(options,"Current brightness",a.effect.brightness);
      btn(options,"Apply brightness",()=> (state.mode==="practice"||confirm("Change physical brightness?"))&&send("activate",{adjust:true,brightness:+b.value,confirm:true}));
    }
    if(!on||(!a.personal&&!a.effect.mode&&!a.effect.tracks&&a.effect.category===1))areaControl(options,a);
    else note(options,"Choose static lighting or turn off before changing one area.");
  }
  if(state.production)scheduleSummary(el(side,"div","","compact"));
  else scheduleSummary(panel(side,state.authority?"Automation on":"Automation paused"));
  el(main,"h2","Favorites");
  const list=el(main,"div","","grid");
  for(const [n,id] of identities())if(state.favorites.includes(id)){
    const b=btn(list,n,()=>controls()&&(state.mode==="practice"||!previewOnly(id))?activate(id,state.preferences.brightness??undefined):show(n),"favcard");
    b.setAttribute("aria-label",n);thumbnail(b,n);
  }
  if(!list.children.length){const empty=panel(list,"Make this space yours");note(empty,"Select a star in Presets for quick access here.");btn(empty,"Browse presets",()=>render("Presets"));}
}
async function show(name){
  const result=await request({op:"preview",name});
  const dlg=el(main,"dialog"),p=panel(dlg,name);dlg.setAttribute("aria-label",name);
  let stop=()=>{};dlg.onclose=()=>{stop();dlg.remove();};
  btn(p,"Close",()=>dlg.close());
  if(result.builtin||!result.frame?.length)note(p,"Controller effect. Exact preview unavailable.");
  else{
    const canvas=el(p,"canvas"), level=rangeField(p,"Preview brightness",result.brightness??255),speed=rangeField(p,"Preview speed",result.speed??64);
    const play=field(p,"Simulate movement",!matchMedia("(prefers-reduced-motion: reduce)").matches,"checkbox");
    const paint=()=>{stop();stop=animate(canvas,play.checked?result:{...result,motion:0,tracks:[]},+speed.value,+level.value);};
    for(const c of [level,speed,play])c.oninput=paint;
    note(p,result.reason||"Local preview only. Animation timing is illustrative.");
    photoChoice(p,paint);boundaries(p);paint();
  }
  dlg.showModal();
}
function library(){
  const filters=row(main),filter=field(filters,"Search","","search");
  const scope=select(filters,"Collection",["All","My Presets","Shared","Favorites"].map(x=>[x,x]));
  const categories=new Set(Object.values(doc().presets).map(r=>r.Category||"Uncategorized"));
  const category=select(filters,"Category",[["","All categories"],...[...categories].map(x=>[x,x])]);
  const grid=el(main,"div","","grid");
  function populate(){
    grid.replaceChildren();
    for(const [name,id] of identities()){
      const mine=state.owners[id]===state.user,raw=doc().presets[name],fav=state.favorites.includes(id),priv=state.private[id],card=state.cards[id];
      if(!name.toLowerCase().includes(filter.value.toLowerCase())||category.value&&category.value!==(raw.Category||"Uncategorized")||
         scope.value==="My Presets"&&!mine||scope.value==="Shared"&&priv||scope.value==="Favorites"&&!fav)continue;
      const p=panel(grid), head=row(p);el(head,"h2",name);
      const star=btn(head,fav?"★":"☆",async()=>{
        const [fresh]=await request({op:"favorite",identity:id});state=fresh;error("");populate();
      },fav?"star chosen":"star");
      star.setAttribute("aria-label",(fav?"Remove favorite ":"Favorite ")+name);
      el(p,"small",(priv?"Personal":"Shared")+" · "+(state.owners[id]||"Household")+" · "+(raw.Category||"Uncategorized"));
      thumbnail(p,name);
      note(p,(motions[card.motion]||"Controller")+" · "+card.lit+" of "+size()+" bulbs lit");
      if(previewOnly(id))note(p,"Preview only · "+previewOnly(id));
      else if(card.segments)el(p,"small","Fits Edge · "+card.segments+" of 30 segments");
      const r=row(p);
      btn(r,"Preview",()=>show(name));
      if(controls()&&(!previewOnly(id)||state.mode==="practice"))btn(r,"Activate",()=>activate(id,state.preferences.brightness??undefined),"accent");
      btn(r,"Duplicate",()=>{const n=prompt("Name your personal copy");if(n)return send("create",{source:name,name:n});});
      if(state.admin||mine){
        if(state.designs[id]?.architecture){
          if(state.admin)btn(r,"Edit",()=>{architecturalSource=name;settingsTab="Architectural lighting";render("Settings");});
        }else btn(r,"Edit",()=>{render("Create");main.replaceChildren();designer(name);});
        if(mine)btn(r,priv?"Share":"Make personal",()=>confirm("Change visibility of "+name+"?")&&send("share",{name,shared:!!priv}));
        btn(r,"Delete",()=>confirm("Delete "+name+"?")&&send("delete",{source:name,name,confirm:name}),"danger");
      }
    }
    if(scope.value==="All"&&!category.value)for(const item of state.native){
      if(!item.name.toLowerCase().includes(filter.value.toLowerCase()))continue;
      const p=panel(grid,item.name);el(p,"small","Controller · "+item.id);
      if(item.preview?.category===1){
        const frame=lightingFrame({effect:item.preview}),cv=el(p,"canvas","","thumb");
        cv.width=480;cv.height=42;cv.setAttribute("aria-label",item.name+" · native pattern");
        const ctx=cv.getContext("2d");
        for(let i=0;i<24;i++){
          ctx.fillStyle=hex(frame[i%frame.length]);ctx.beginPath();ctx.arc(i*20+10,21,6,0,Math.PI*2);ctx.fill();
        }
        btn(p,"Preview",()=>{
          const dlg=el(main,"dialog");
          btn(dlg,"Close",()=>dlg.close());
          dlg.onclose=()=>dlg.remove();
          patternView(dlg,item.preview,item.name);
          dlg.showModal();
        });
      }else note(p,"Preview unavailable · firmware effect or incomplete definition.");
      if(item.local)btn(p,"Save local copy",()=>{const n=prompt("Local name",item.name);if(n)return send("create",{native:item.scheduleID,name:n});});
      else note(p,"Exact local copy unavailable.");
      if(item.playable&&controls())btn(p,"Activate",()=>activate(item.scheduleID));
    }
    if(!grid.children.length)note(grid,"No matching presets. Try another filter or create your first design.");
  }
  filter.oninput=scope.onchange=category.onchange=populate;populate();
}
window.addEventListener("DOMContentLoaded",async()=>{
  try{[state,csrf]=await request({op:"state"});if(state.photos.length)await loadPhoto(0);render("Home");}
  catch{ /* Sign in on a new browser session. */ }
});
