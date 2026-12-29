"use strict";

let photoRequest = 0, settingsTab = "";
const thumbnails = new Map();

function miniature(image) {
  const scale=Math.min(1,144/Math.max(image.width,image.height));
  const c=document.createElement("canvas");
  c.width=Math.max(1,Math.round(image.width*scale));
  c.height=Math.max(1,Math.round(image.height*scale));
  c.getContext("2d").drawImage(image,0,0,c.width,c.height);
  return c.toDataURL("image/jpeg",0.68);
}

async function readImage(index) {
  const entry=state.photos[index];
  const data=await request({op:"settings.readPhoto",index});
  const image=new Image();
  image.src=data.image; image.points=data.points; image.key=entry.key;
  await image.decode();
  return image;
}

async function loadPhoto(index = photoIndex) {
  const current=++photoRequest;
  if(index>=state.photos.length)index=0;
  photoIndex=index;photo=null;
  if(!state.photos[index])return;
  try {
    const image=await readImage(index);
    if(current===photoRequest){
      photo=image;
      thumbnails.set(image.key,miniature(image));
    }
  } catch(e) {
    if(current===photoRequest) error("Unable to open photograph. Refresh and review. "+e.message);
  }
}

function gallery(parent,selectView) {
  const strip=el(parent,"div","","photo-strip");
  const entries=state.photos;
  if(!entries.length)return;
  const images=entries.map((item,index)=>{
    const button=btn(strip,item.name,()=>selectView(index),index===photoIndex?"accent":"");
    const img=new Image();img.alt="";img.loading="lazy";img.decoding="async";
    button.prepend(img);
    if(thumbnails.has(item.key))img.src=thumbnails.get(item.key);
    return img;
  });
  async function populate() {
    if(entries.some(x=>!thumbnails.has(x.key))){
      const values=await request({op:"settings.thumbnails"});
      if(!strip.isConnected||entries!==state.photos)return;
      for(const [key,value] of Object.entries(values))if(value)thumbnails.set(key,value);
    }
    for(const [index,item] of entries.entries()){
      if(!strip.isConnected||entries!==state.photos)return;
      if(thumbnails.has(item.key))images[index].src=thumbnails.get(item.key);
      else {
        // Older installations lack thumbnails. Decode only visible legacy views.
        const observer=new IntersectionObserver(async records=>{
          if(!records.some(r=>r.isIntersecting))return;
          observer.disconnect();
          try{
            const image=await readImage(index);
            if(strip.isConnected&&entries===state.photos){
              images[index].src=miniature(image);
              thumbnails.set(item.key,images[index].src);
            }
          }catch{images[index].remove();}
        });
        observer.observe(images[index]);
        registerCleanup(()=>observer.disconnect());
      }
    }
  }
  populate().catch(()=>error("Could not load thumbnails. Refresh and try again."));
}

function settingsSection(parent,title) {
  const section = panel(parent), details = el(section,"details");
  const heading = el(details,"summary",title);
  details.open = settingsTab === title;
  heading.onclick = ()=>{settingsTab = details.open ? "" : title;};
  return details;
}

function setupImport(parent) {
  const p = panel(parent,"Bring your household from V1");
  note(p,"Select a private V1 backup before saving a new layout. Your original file stays unchanged. Imported schedules start paused.");
  const input = field(p,"Household backup","","file");
  input.accept = ".json,application/json";
  const plans = el(p,"div");
  input.onchange = async ()=>{
    plans.replaceChildren();error("");
    try {
      const file = input.files[0];
      if (!file) return;
      if (file.size > 4*1024*1024) throw Error("Choose a V1 archive no larger than 4 MiB.");
      const archive = await file.text();
      let payload;
      try {payload=JSON.parse(archive).payload;} catch {}
      if (!payload?.current?.document || !payload?.plans) throw Error("Use a complete V1 household backup with schedules and library.");
      const doc = payload.current.document;
      note(plans,"Before verification · "+doc.zones?.length+" runs, "+Object.keys(doc.presets||{}).length+" presets");
      const keys = Object.keys(payload.plans);
      const plan = keys.length ? select(plans,"Schedule collection",keys.map(k=>[k,
        k.slice(0,8)+"… · "+payload.plans[k]?.zone+" · "+payload.plans[k]?.rules?.length+" windows"])) : null;
      btn(plans,"Verify and import",()=>confirm("Copy this V1 household into this empty installation?") &&
        send("import",{archive,plan:plan?.value},"Home"),"accent");
    } catch (ex) {error(ex.message);}
  };
}

function personalSettings(parent) {
  const p = panel(parent,"Your preferences");
  const prefs=state.preferences;
  const theme=select(p,"Appearance",[["system","System"],["light","Light"],["dark","Dark"]],prefs.theme);
  const custom=field(p,"Override saved preset brightness",prefs.brightness!==null,"checkbox");
  const value=field(p,"Default brightness",Math.round((prefs.brightness??255)*100/255),"range");
  value.min=1;value.max=100;
  const hint=note(p,"");
  const update=()=>{
    value.disabled=!custom.checked;
    hint.textContent=custom.checked?value.value+"% when you activate a preset.":"Each preset uses its saved brightness.";
  };
  custom.onchange=value.oninput=update;
  update();
  btn(p,"Save preferences",()=>send("settings.preferences",{theme:theme.value,
    brightness:custom.checked?Math.round(Number(value.value)*255/100):null}),"accent");
  const security=settingsSection(parent,"Change my password");
  const old=field(security,"Current password","","password"),password=field(security,"New password · 14–128 characters","","password");
  const repeat=field(security,"Repeat new password","","password");
  old.autocomplete="current-password";password.autocomplete=repeat.autocomplete="new-password";
  note(security,"Changing your password signs you out on every device.");
  btn(security,"Change password",async()=>{
    if(password.value!==repeat.value)throw Error("Enter the same new password twice.");
    await request({op:"settings.password",current:old.value,password:password.value});
    location.reload();
  });
}

function membersSettings(parent) {
  const p=settingsSection(parent,"Household members");
  const list=el(p,"div","","grid");
  for(const m of state.members) {
    const card=panel(list,m.name+(m.name===state.user?" · you":""));
    note(card,(m.admin?"Administrator":"Family member")+(m.disabled?" · disabled":""));
    if(m.name===state.user)continue;
    const actions=row(card);
    if(state.mode==="control"&&!m.admin&&!m.disabled){
      if(state.piScheduler&&m.liveAccess)btn(actions,m.scheduleAccess?"Revoke schedule switches":"Allow schedule switches",()=>{
        if(confirm("Change permission to enable or disable future windows for "+m.name+"? Their session will end."))
          return send("settings.scheduleAccess",{name:m.name,allow:!m.scheduleAccess,confirm:true});
      });
      note(card,m.liveAccess?"Can operate physical lights":"Live control off");
      btn(actions,m.liveAccess?"Revoke live control":"Allow live control",()=>{
        const prompt=m.liveAccess?"Remove physical lighting access for ":"Allow physical lights, including Off, Manual and Native Timer, for ";
        if(confirm(prompt+m.name+"? This will end their active sessions."))
          return send("settings.liveAccess",{name:m.name,allow:!m.liveAccess,confirm:true});
      });
    }
    btn(actions,m.disabled?"Enable":"Disable",()=>{
      if(confirm((m.disabled?"Enable ":"Disable ")+m.name+"? All previous sessions will close."))
        return send(m.disabled?"settings.enable":"disable",{name:m.name,confirm:true});
    });
    btn(actions,m.admin?"Make family member":"Make administrator",()=>{
      if(confirm("Change "+m.name+"’s permissions and end active sessions?"))
        return send("settings.role",{name:m.name,admin:!m.admin,confirm:true});
    });
    const details=el(card,"details");
    el(details,"summary","Reset password");
    const pass=field(details,"New password · 14–128 characters","","password");pass.autocomplete="new-password";
    btn(details,"Reset password",()=>confirm("Replace "+m.name+"’s password and sign out their devices?")&&
      send("settings.reset",{name:m.name,password:pass.value,confirm:true}));
  }
  const add=panel(p,"New member");
  const name=field(add,"Username · 3–32 lowercase letters, numbers, dashes or underscores");
  const pass=field(add,"Password · 14–128 characters","","password");pass.autocomplete="new-password";
  const admin=field(add,"Administrator",false,"checkbox");
  btn(add,"Add member",()=>send("user",{name:name.value.trim(),password:pass.value,admin:admin.checked}));
}

async function photoData(file) {
  if(!file||file.size>12*1024*1024||!["image/jpeg","image/png","image/webp"].includes(file.type))
    throw Error("Choose a JPEG, PNG or WebP under 12 MiB.");
  const image=await createImageBitmap(file);
  const scale=Math.min(1,1600/Math.max(image.width,image.height));
  const c=document.createElement("canvas");
  c.width=Math.max(1,Math.round(image.width*scale));c.height=Math.max(1,Math.round(image.height*scale));
  c.getContext("2d").drawImage(image,0,0,c.width,c.height);image.close();
  return c.toDataURL("image/jpeg",0.83);
}

function photoSettings(parent) {
  const p=settingsSection(parent,"House photographs");
  note(p,"Saved privately on this host. Everyone in the household can see these photographs and area paths.");
  note(p,state.photos.length+" of "+state.photoLimit+" photographs.");
  if(state.photos.length>=state.photoLimit)note(p,"All slots are full. An administrator can replace or remove a photograph.");
  gallery(p,async index=>{await loadPhoto(index);render("Settings");});
  const r=row(p);
  if(state.photos.length)btn(r,"Strip view",async()=>{await loadPhoto(-1);render("Settings");});
  const holder=el(p,"div");
  if(!state.admin){
    if(photo) {
      const preview=el(holder,"img","","house-view");
      preview.alt=state.photos[photoIndex].name;
      preview.src=photo.src;
    }
    return;
  }
  function editor(index, image, points, title) {
    holder.replaceChildren();
    const name=field(holder,"View name",title);
    const groups=zones();
    const choose=select(holder,"1 · Select an area",groups.map((g,i)=>[i,g.name]));
    note(holder,"2 · Tap the first bulb, corners and last bulb in wiring order. Map only the areas visible in this view.");
    const canvas=el(holder,"canvas");canvas.tabIndex=0;
    canvas.setAttribute("aria-label","Photograph map. Move the cursor with arrow keys, press Enter to place a point.");
    const feedback=note(holder,"");feedback.setAttribute("aria-live","polite");
    const ctx=canvas.getContext("2d");
    canvas.width=image.width;canvas.height=image.height;
    let cursor=null;
    function redraw(){
      ctx.drawImage(image,0,0);
      const stroke=Math.max(2,canvas.width/250);
      points.forEach((path,i)=>{
        ctx.fillStyle=ctx.strokeStyle=i===+choose.value?"#fcd34d":"#5eead4";
        ctx.lineWidth=stroke;
        ctx.beginPath();
        for(const [x,y] of path)ctx.lineTo(x*canvas.width/10000,y*canvas.height/10000);
        ctx.stroke();
        for(const [x,y] of path){
          ctx.beginPath();ctx.arc(x*canvas.width/10000,y*canvas.height/10000,stroke*1.4,0,Math.PI*2);ctx.fill();
        }
      });
      if(cursor){
        ctx.strokeStyle="white";ctx.beginPath();
        ctx.arc(cursor[0]*canvas.width/10000,cursor[1]*canvas.height/10000,stroke*2,0,Math.PI*2);
        ctx.stroke();
      }
      feedback.textContent=groups[+choose.value].name+" · "+points[+choose.value].length+" points · "+
        points.filter(line=>line.length>1).length+" areas mapped";
    }
    choose.onchange=redraw;
    function add(point){
      if(points[+choose.value].length>=128){error("Use no more than 128 points per area.");return;}
      points[+choose.value].push(point);redraw();
    }
    canvas.onclick=e=>{
      const box=canvas.getBoundingClientRect();
      add([Math.round(10000*(e.clientX-box.left)/box.width),Math.round(10000*(e.clientY-box.top)/box.height)]);
    };
    canvas.onkeydown=e=>{
      if(!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight","Enter"].includes(e.key))return;
      e.preventDefault();cursor??=[5000,5000];
      if(e.key==="Enter")return add([...cursor]);
      const axis=["ArrowUp","ArrowDown"].includes(e.key)?1:0;
      const delta=(["ArrowDown","ArrowRight"].includes(e.key)?1:-1)*(e.shiftKey?10:100);
      cursor[axis]=Math.min(10000,Math.max(0,cursor[axis]+delta));redraw();
    };
    const actions=row(holder);
    btn(actions,"Undo point",()=>{points[+choose.value].pop();redraw();});
    btn(actions,"Clear path",()=>{points[+choose.value]=[];redraw();});
    btn(actions,"Next area",()=>{choose.value=(+choose.value+1)%groups.length;redraw();});
    btn(actions,"Save photograph and paths",async()=>{
      if(points.some(line=>line.length===1))throw Error("Each mapped area needs at least two points.");
      await send("settings.photo",{index,thumbnail:miniature(image),photo:{name:name.value.trim(),image:image.src,points}});
    },"accent");
    if(index!==null){
      const file=field(holder,"Replacement photograph","","file");
      file.accept="image/jpeg,image/png,image/webp";
      btn(holder,"Replace photograph",async()=>{
        holder.inert=true;
        const next=new Image();
        try{next.src=await photoData(file.files[0]);await next.decode();}
        finally{holder.inert=false;}
        const warning=next.width!==image.width||next.height!==image.height?
          "Dimensions or orientation changed. Check alignment carefully. ":"";
        if(confirm(warning+"Keep the current paths on this replacement? Review positions before saving."))
          editor(index,next,points,name.value);
      });
      const order=row(holder);
      for(const [label,target] of [["Move earlier",index-1],["Move later",index+1]]){
        if(target>=0&&target<state.photos.length)btn(order,label,async()=>{
          if(!confirm("Move this saved view? Save any edits first or they will be lost."))return;
          await send("settings.movePhoto",{index,target});
        });
      }
    }
    if(index!==null)btn(actions,"Remove photograph",()=>confirm("Remove this photograph and all its paths?")&&
      send("settings.removePhoto",{index,confirm:true}),"danger");
    redraw();
  }
  if(photo&&state.photos[photoIndex])editor(photoIndex,photo,
      structuredClone(photo.points),state.photos[photoIndex].name);
  if(state.photos.length<state.photoLimit){
    const file=field(p,"New photograph","","file");file.accept="image/jpeg,image/png,image/webp";
    btn(p,"Map new photograph",async()=>{
      holder.inert=true;
      const img=new Image();
      try{img.src=await photoData(file.files[0]);await img.decode();}
      finally{holder.inert=false;}
      editor(null,img,zones().map(g=>state.photos.length?[]:structuredClone(g.points||[])),"");
    });
  }
}

function backupSettings(parent){
  const p=settingsSection(parent,"Backups and recovery");
  note(p,"Backups contain sensitive household data. Recovery creates a separate paused test copy. Your running home stays unchanged.");
  const results=note(p,"");results.setAttribute("aria-live","polite");
  const ids=[...(state.backups||[])];
  const files=select(p,"Host backups",ids.map(id=>[id,id]));
  const buttons=row(p);
  async function doBackup(op){
    if(op!=="backup"&&!files.value)throw Error("Choose a backup first.");
    if(op==="recover"&&!confirm("Create a separate paused rehearsal using this backup?"))return;
    const result=await request({op,id:files.value,confirm:true});
    if(op==="backup"&&result.id){
      el(files,"option",result.id).value=result.id;files.value=result.id;
    }
    error("");results.textContent=result.message;
  }
  btn(buttons,"Create backup",()=>doBackup("backup"));
  btn(buttons,"Verify",()=>doBackup("verify"));
  btn(buttons,"Recover test copy",()=>doBackup("recover"));
}

function areaSettings(parent){
  const p=settingsSection(parent,"Areas and shortcuts");
  note(p,"These logical areas leave physical wiring and bulb numbers unchanged. Split or move a boundary only after reviewing the impact.");
  const groups=structuredClone(zones());
  const edit=el(p,"div");
  const describe=g=>g.name+" · "+g.ranges.map(r=>r.join("–")).join(", ");
  function refresh(index){
    edit.replaceChildren();
    const selected=select(edit,"Area",groups.map((g,i)=>[i,describe(g)]),index);
    selected.onchange=()=>refresh(+selected.value);
    const group=groups[index], next=groups[index+1];
    const name=field(edit,"Area name",group.name);
    name.oninput=()=>group.name=name.value.trim();
    if(group.points.length)btn(edit,"Clear original mapped path",()=>{group.points=[];refresh(index);});
    if(group.ranges.length===1){
      const [start,end]=group.ranges[0];
      if(end>start){
        const split=field(edit,"First area's last bulb",Math.floor((start+end)/2),"number");
        btn(edit,"Split area",()=>{
          if(!Number.isInteger(+split.value)||+split.value<start||+split.value>=end)
            throw Error("Choose a boundary from "+start+" to "+(end-1)+".");
          group.ranges[0][1]=+split.value;
          groups.splice(index+1,0,{name:group.name+" 2",description:"",ranges:[[+split.value+1,end]],points:[]});
          refresh(index+1);
        });
      }
      if(next?.ranges.length===1&&next.ranges[0][0]===end+1){
        const move=field(edit,"Correct bulb count by moving boundary with "+next.name,end-start+1,"number");
        btn(edit,"Adjust boundary",()=>{
          const n=+move.value;
          if(!Number.isInteger(n)||n<1||start+n>next.ranges[0][1])throw Error("Keep at least one bulb in each area.");
          group.ranges[0][1]=start+n-1;next.ranges[0][0]=start+n;refresh(index);
        });
        btn(edit,"Merge with "+next.name,()=>{
          group.ranges[0][1]=next.ranges[0][1];groups.splice(index+1,1);refresh(index);
        });
      }
    }
  }
  refresh(0);
  btn(p,"Review and save areas",async()=>{
    const impact=await request({op:"settings.areas",groups});
    if(confirm(groups.map(describe).join("\n")+"\n"+impact.before+" → "+impact.after+" areas. "+
      impact.bulbs+" bulbs, "+impact.schedules+" schedules, "+impact.photos+" photos and "+impact.shortcuts+
      " shortcuts. Existing lighting patterns stay fixed. Save?"))await send("settings.areas",{groups,confirm:true});
  },"accent");
  const shortcuts=panel(p,"Reusable area groups");
  note(shortcuts,"Groups can overlap. Changing a group never changes saved designs, schedules or wiring.");
  const editor=el(shortcuts,"div");
  function editGroup(index){
    editor.replaceChildren();
    const item=state.shortcuts[index];
    const name=field(editor,"Area group name",item?.name||"");
    name.maxLength=64;
    const chips=el(editor,"div","","chips");
    const checks=zones().map((g,i)=>field(chips,g.name,item?.groups.includes(i),"checkbox"));
    const actions=row(editor);
    btn(actions,item?"Save group changes":"Create area group",()=>send("settings.shortcut",
      {index,name:name.value.trim(),groups:checks.flatMap((x,i)=>x.checked?[i]:[])}),"accent");
    if(item)btn(actions,"Cancel",()=>editGroup());
    if(item)name.focus();
  }
  editGroup();
  for(const [index,item] of state.shortcuts.entries()){
    note(shortcuts,item.name+" · "+item.groups.map(i=>zones()[i].name).join(", "));
    const actions=row(shortcuts);
    btn(actions,"Edit "+item.name,()=>editGroup(index));
    btn(actions,"Remove "+item.name,()=>confirm("Remove this group? Saved presets will stay unchanged.")&&send("settings.removeShortcut",{index,confirm:true}));
  }
}

function settings(){
  personalSettings(main);
  photoSettings(main);
  if(state.admin){
    architecturalSettings(main);
    if(state.matter)matterSettings(main,state.matter);
    if(state.remote)remoteSettings(main,state.remote);
    membersSettings(main);
    areaSettings(main);
    backupSettings(main);
    const c=settingsSection(main,"Controller and automation safety");
    note(c,state.mode==="practice"?"Practice only. No physical commands.":state.pin?"Selected controller · "+state.pin.slice(-8):"No controller selected.");
    note(c,state.mode==="observe"?"Observation only. You cannot activate lights.":"Global movement, speed and brightness. Up to 30 physical segments. Native changes remain locked.");
    note(c,state.authority?"App automation enabled.":"App automation paused. Native timers are separate.");
    if(state.mode!=="practice"&&!state.pin){
      note(c,"Enroll credentials privately on the host before discovery.");
      btn(c,"Find controllers",()=>send("discover"));
      for(const d of state.devices)btn(c,d.name+" · "+d.key.slice(-8),()=>confirm("Select "+d.name+" ("+d.key.slice(-8)+") for read-only review?")&&send("select",{pin:d.key,confirm:true}));
    }
    if(state.pin)btn(c,"Review state",()=>send("review"));
    if(state.controller){
      const info=state.controller;
      note(c,info.name+" · firmware "+info.firmware+" · "+doc().zones.length+" areas · "+size()+" bulbs");
      for(const [port,start,end] of info.ports)note(c,"Port "+port+" · "+start+"–"+end);
      if(state.verified)note(c,"Controller and wiring verified by administrator.");
      else if(!state.conflict)btn(c,"Verify controller and layout",()=>{
        if(confirm("I recognize "+info.name+" ("+state.pin.slice(-8)+") and confirm my "+size()+" bulbs match the reviewed wiring. This does not turn on the lights."))return send("verifyController",{pin:state.pin,confirm:true},"Home");
      });
    }
    if(state.pending&&state.ready)btn(c,"Reconcile",()=>confirm(state.automatic?"Accept reviewed playback until the next scheduled change?":"Accept reviewed playback and leave scheduling paused?")&&send("reconcile",{confirm:true}));
    const log=settingsSection(main,"Recent activity");
    if(state.production){
      if(state.scheduleFault)note(c,state.scheduleFault);
      if(!state.modeScheduling&&state.playback&&state.playback.mode!==2&&!location.hostname.endsWith(".ts.net"))
        btn(c,"Use Native Timer",()=>confirm("Let the native rules control lighting now?")&&send("switch",{target:2,confirm:true}));
      if(state.modeScheduling&&!location.hostname.endsWith(".ts.net"))btn(c,"Use Native Timer",()=>{
        if(confirm("Release app scheduling to Native Timer? Lights may change immediately. Activating a preset can reclaim the current plan."))return send("returnTimer",{confirm:true});
      });
      btn(log,"Download safe diagnostics",()=>{
        const data={status:state.connection,scheduler:state.scheduler,events:state.diagnostics};
        const a=el(log,"a","");a.download="lighting-diagnostics.json";
        a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
        a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
      });
    }
    const term=field(log,"Search activity","","search"),list=el(log,"ol");
    function filter(){
      list.replaceChildren();
      for(const [when,message] of state.history){
        const stamp=new Date(when).toLocaleString(undefined,{timeZone:state.plan.zone,dateStyle:"medium",timeStyle:"short"});
        if(!(stamp+" "+message).toLowerCase().includes(term.value.toLowerCase()))continue;
        const line=el(list,"li");el(line,"small",stamp);el(line,"div",message);
      }
      if(!list.children.length)el(list,"li","No matching activity.");
    }
    term.oninput=filter;filter();
  }
  const about=settingsSection(main,"About this installation");
  note(about,"Trimlight Control Center V2");
  if(state.admin)note(about,"Before updating, back up and verify your household. Install a trusted package separately and test recovery before switching. Automatic updates are disabled.");
}

function remoteSettings(parent,status){
  const box=settingsSection(parent,"Remote Access");
  note(box,"Local access · "+status.local.map(host=>"https://"+host).join(" · "));
  note(box,status.installed?"Tailscale installed":"Tailscale is optional and is not installed.");
  if(status.installed){
    note(box,!status.fresh?"Health report expired or unavailable. Remote access blocked.":
      status.enabled?"Remote access enabled":status.configured?"Configured · remote access blocked":"Remote access disabled");
    if(status.fresh)note(box,"Tailscale "+(status.connected?"ready":"offline or needs setup")+
      " · Serve "+(status.serve?"verified":"inactive")+" · Gateway "+(status.gateway?"running":"inactive"));
  }
  if(status.host){
    const url=field(box,"Private address","https://"+status.host);
    url.readOnly=true;
    btn(box,"Copy address",async()=>{
      try{await navigator.clipboard.writeText(url.value);note(box,"Address copied.");}
      catch{url.select();note(box,"Select Copy on your device.");}
    });
  }
  note(box,"On the Pi follow TAILSCALE.md. Restrict household grants first, enable MagicDNS and HTTPS, then run sudo trimlight remote on followed by the exact Pi hostname ending in .ts.net.");
  note(box,"To disable only remote access, run sudo trimlight remote off on the Pi. If unavailable, check device approval, expiry, tailscale status and tailscale serve status. Allow one minute for updates. Sign in separately at each address.");
  btn(box,"Refresh access status",()=>send("state"));
}

function matterSettings(parent,m){
  const p=settingsSection(parent,"Matter");
  note(p,(m.enabled?"Enabled":"Disabled")+" · "+(m.online?"Service connected · "+m.fabrics+" fabrics":"Service offline"));
  note(p,"Experimental. Anyone authorized by the paired ecosystem can operate exposed lights. Manual changes last until the next scheduled event.");
  note(p,"Exterior House Lights is always included when enabled. Choose up to 15 more. Presets and solid colors are momentary On actions. Areas use white or dark on static lighting.");
  const choices=Object.entries(m.choices).map(([id,name])=>
    [id,field(p,id.split("-")[0]+" · "+name,m.selected.includes(id),"checkbox")]);
  const colors=field(p,"Optional whole-house RGB actions · six hex digits separated by spaces",m.colors.join(" "));
  const actions=row(p);
  btn(actions,"Enable and save",()=>{
    if(confirm("Allow the paired ecosystem to control these physical lights?"))
      return send("matter.enable",{selected:choices.filter(([,c])=>c.checked).map(([id])=>id),
        colors:colors.value.toUpperCase().split(/\s+/).filter(Boolean)});
  });
  if(m.enabled)btn(actions,"Disable Matter",()=>send("matter.disable"));
  const secret=el(p,"div");
  let clear;
  const hide=()=>{clearTimeout(clear);secret.replaceChildren();};
  registerCleanup(hide);
  if(m.enabled&&m.online&&!m.fabrics){
    btn(actions,"Open pairing for 3 minutes",async()=>{
      if(!confirm("Allow a nearby Matter administrator to pair? Keep the setup code private."))return;
      await request({op:"matter.open",confirm:true});
      note(secret,"Wait a few seconds, then show the pairing code.");
    });
    btn(actions,"Show pairing code",async()=>{
      hide();
      const {code,qr,seconds}=await request({op:"matter.codes"});
      if(!p.isConnected)return;
      const n=Math.sqrt(qr.length),cv=el(secret,"canvas");
      cv.width=cv.height=(n+8)*6;
      cv.style.width="min(100%, 240px)";
      const ctx=cv.getContext("2d");
      ctx.fillStyle="white";ctx.fillRect(0,0,cv.width,cv.height);
      ctx.fillStyle="black";
      for(let i=0;i<qr.length;i++)if(qr[i]==="1")ctx.fillRect((4+i%n)*6,(4+Math.floor(i/n))*6,6,6);
      note(secret,"Private setup code · "+code);
      btn(secret,"Hide",hide);clear=setTimeout(hide,seconds*1000);
    });
  }
  btn(actions,"Refresh status",()=>send("state"));
  btn(actions,"Reset pairing",()=>{
    if(confirm("Revoke all Matter fabrics and clear endpoint selections? Pair again to resume."))
      return send("matter.reset",{confirm:true});
  });
  for(const line of m.activity)note(p,line);
  btn(p,"Download Matter diagnostics",()=>{
    const {enabled,online,fabrics,activity}=m;
    const url=URL.createObjectURL(new Blob([JSON.stringify({enabled,online,fabrics,activity})],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="matter-status.json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
}
