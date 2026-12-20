"use strict";

// Placement, color and movement stay in the draft until Save. No controller requests.
function designer(source){
  const identity=source&&state.record.identities[source];
  const saved=identity&&state.designs[identity], old=source&&doc().presets[source];
  const legacy=Boolean(old&&!saved);
  const studio=el(main,"div","","studio");
  const intro=panel(studio,source?"Edit "+source:"1 · Choose where to light");
  const choices=row(intro);
  const scope=legacy?null:select(choices,"Coverage",[["whole","Whole House"],["areas","Custom Areas"]],saved&&!saved.whole?"areas":"whole");
  const name=field(choices,"Preset name",source||"");
  name.maxLength=64;
  const category=field(choices,"Category",old?.Category||"");
  category.maxLength=64;
  category.placeholder="Holiday, game day, everyday…";
  const canShare=!source||state.owners[identity]===state.user;
  const shared=field(intro,"Share with everyone at home",source&&!state.private[identity],"checkbox");
  shared.disabled=!canShare;
  note(intro,canShare?"Leave unchecked to keep this preset personal.":"Only the creator can make this household design private.");
  const blocks=[],groups=zones();
  const bulbCount=z=>z.ranges.reduce((sum,[a,b])=>sum+b-a+1,0);
  const sequence=panel(studio,legacy?"2 · Saved colors":"2 · Build your color pattern");
  const coverage=note(sequence,""), areaList=el(sequence,"div");
  const more=btn(sequence,"Add group",()=>{add();update();});
  const edits=new Map();
  for(const [a,b,c] of saved?.overrides||[])for(let i=a;i<=b;i++)edits.set(i,c);
  let offset,continuous,strip,drawStrip;
  if(!legacy){
    offset=field(sequence,"Starting offset · shift right by bulbs",saved?.offset??0,"number");
    offset.min=0;offset.max=doc().zones.at(-1).End-1;
    continuous=field(sequence,"Continue across selected areas in bulb order",saved?.continuous,"checkbox");
    note(sequence,"Offset wraps the pattern. Unchecked restarts at each selected range.");
    const advanced=el(sequence,"details");
    el(advanced,"summary","Advanced · individual bulbs");
    note(advanced,"Edits apply to the starting pattern, including outside selected areas. Movement can shift colors.");
    const relative=select(advanced,"Number from",[["","Whole house"],...groups.map((g,i)=>[i,g.name])],"");
    relative.setAttribute("aria-label","Number from");
    const range=row(advanced), first=field(range,"First bulb",1,"number"),last=field(range,"Through bulb",1,"number");
    const pick=colorPicker(advanced,"Bulb edit color","#ffffff");
    const controls=row(advanced);
    const indices=()=>relative.value===""?Array.from({length:doc().zones.at(-1).End},(_,i)=>i+1):
      groups[+relative.value].ranges.flatMap(([a,b])=>Array.from({length:b-a+1},(_,i)=>a+i));
    function edit(color){
      const ids=indices(),a=+first.value,b=+last.value;
      if(!Number.isInteger(a)||!Number.isInteger(b)||a<1||b<a||b>ids.length)throw Error("Choose a range from 1 to "+ids.length);
      if(color!==null&&!/^#[0-9a-f]{6}$/i.test(color))throw Error("Choose a valid color.");
      for(const id of ids.slice(a-1,b))if(color===null)edits.delete(id);else edits.set(id,color);
      update();
    }
    btn(controls,"Paint bulbs",()=>edit(pick.value));
    btn(controls,"Darken bulbs",()=>edit("#000000"));
    btn(controls,"Restore pattern",()=>edit(null));
    const count=note(advanced,"");
    strip=el(advanced,"div","","bulb-strip");
    const mark=()=>{
      for(const b of strip.children){
        const n=+b.dataset.position;
        b.setAttribute("aria-pressed",String(n>=+first.value&&n<=+last.value));
      }
    };
    first.oninput=last.oninput=mark;
    relative.onchange=()=>{first.value=last.value=1;update();};
    drawStrip=frame=>{
      strip.replaceChildren();
      count.textContent=edits.size+" edited · tap a bulb to select its position";
      indices().forEach((id,i)=>{
        const button=btn(strip,String(i+1),()=>{first.value=last.value=i+1;mark();});
        button.dataset.position=i+1;
        button.setAttribute("aria-label","Position "+(i+1)+" · house bulb "+id);
        button.title="House bulb "+id;
        const dot=el(button,"canvas");dot.width=dot.height=16;
        const ctx=dot.getContext("2d");ctx.fillStyle=hex(frame[id-1]);ctx.fillRect(0,0,16,16);
        button.classList.toggle("accent",edits.has(id));
      });
      mark();
    };
    advanced.ontoggle=()=>{if(advanced.open)update();};
  }
  const motion=panel(studio,"3 · Fine-tune the lights");
  const brightness=rangeField(motion,"Brightness",saved?.brightness??old?.Brightness??128);
  const independent=field(motion,"Animate groups independently · simulation only",saved?.independent??false,"checkbox");
  const sharedMotion=row(motion);
  const labels=["Static","Chase forward","Chase backward","Middle out","Outside in","Stars","Breath","Comet forward","Comet backward","Comet out","Comet in","Wave forward","Wave backward","Wave out","Wave in","Strobe · preview disabled","Solid fade"];
  const options=labels.map((n,i)=>[i,n]);
  const mode=select(sharedMotion,"Movement",old?.Type==="Builtin"?[[old.Mode,"Built-in "+old.Mode]]:options,saved?.mode??old?.Mode??0);
  const speed=rangeField(sharedMotion,"Speed",saved?.speed??old?.Speed??64);
  const preview=panel(studio,"Lighting preview");
  const canvas=el(preview,"canvas");
  canvas.setAttribute("aria-label","Simulation of your selected lighting");
  const status=note(preview,"");
  status.setAttribute("role","status");
  const controls=row(preview);
  let playing=!matchMedia("(prefers-reduced-motion: reduce)").matches;
  let stop=()=>{}, ready=false, lastRequest, timeout;
  const play=btn(controls,"Play",()=>{playing=!playing;update();});
  const reset=btn(controls,"Restart",()=>{playing=true;update();});
  const details=el(preview,"details");
  el(details,"summary","Advanced · segments and physical layout");
  const budget=el(preview,"strong","");
  const encoding=note(details,"");
  for(const z of doc().zones)note(details,z.Name+" · "+z.Start+"–"+z.End+" · Count "+z.Count);
  const saveRow=row(preview);
  const save=btn(saveRow,"Save preset",()=>submit(false),"accent");
  const copy=source&&btn(saveRow,"Save variation",()=>submit(true));
  btn(saveRow,"Cancel",()=>render("Presets"));
  function editorData(){
    const whole=scope.value==="whole";
    const overrides=[];
    for(const [id,c] of [...edits].sort(([a],[b])=>a-b)){
      const last=overrides.at(-1);
      if(last&&last[1]+1===id&&last[2]===c)last[1]=id;else overrides.push([id,id,c]);
    }
    return {whole,offset:+offset.value,continuous:continuous.checked,overrides,independent:!whole&&independent.checked,mode:+mode.value,speed:+speed.value,
      brightness:+brightness.value,areas:activeBlocks().map(x=>x.read())};
  }
  function activeBlocks(){
    const current=blocks.filter(x=>x.group.isConnected);
    return scope.value==="whole"?current.slice(0,1):current;
  }
  function payload(){
    return legacy?{name:source,mode:+mode.value,speed:+speed.value,brightness:+brightness.value}:{draft:editorData()};
  }
  function submit(variation){
    if(!ready||JSON.stringify(payload())!==lastRequest)throw Error("Wait for the updated preview before saving.");
    const value=name.value.trim();
    if(!value)throw Error("Give your preset a name.");
    if(variation&&value===source)throw Error("Choose a new name for the variation.");
    if(!variation&&source!==value&&Object.hasOwn(doc().presets,value))throw Error("Choose a different preset name.");
    return send(source&&!variation?"edit":"create",{...payload(),name:value,source,
      category:category.value.trim(),shared:variation?false:shared.checked},"Presets");
  }
  function add(area){
    const group=el(areaList,"details");group.open=true;
    const title=el(group,"summary","Color sequence");
    const inside=panel(group);
    const assignment=el(inside,"div");
    const label=field(assignment,"Group name",area?.name||"Group "+(blocks.length+1));
    label.maxLength=64;
    const shortcuts=row(assignment);
    const chips=el(assignment,"div","","chips");
    const checks=groups.map((z,i)=>field(chips,z.name+" · "+bulbCount(z),area?.groups?.includes(i),"checkbox"));
    const other=()=>new Set(activeBlocks().filter(x=>x.group!==group).flatMap(x=>x.read().groups));
    const choose=(indexes,remaining=false)=>{
      const taken=other();
      checks.forEach((c,i)=>c.checked=!taken.has(i)&&(indexes.includes(i)||remaining&&!c.checked));
      update();
    };
    btn(shortcuts,"Select All",()=>choose(groups.map((_,i)=>i)));
    btn(shortcuts,"Clear All",()=>choose([]));
    btn(shortcuts,"Remaining Areas",()=>choose(checks.flatMap((c,i)=>c.checked?[i]:[]),true));
    for(const shortcut of state.shortcuts||[])btn(shortcuts,shortcut.name,()=>choose(shortcut.groups));
    const groupMotion=row(assignment);
    const movement=select(groupMotion,"Group motion",options,area?.mode??+mode.value);
    const pace=rangeField(groupMotion,"Group speed",area?.speed??+speed.value);
    const steps=el(inside,"div"), sequence=[];
    function step(rgb="#ff4433",count=3){
      const p=el(steps,"div","","color-step");
      const color=colorPicker(p,"Color",rgb,update);
      const r=row(p);
      const length=field(r,"Bulbs per color",count,"number");
      length.min="1";length.max="60";length.step="1";
      btn(r,"Remove color",()=>{p.remove();update();});
      sequence.push({p,read:()=>({color:color.value,count:Number(length.value)})});
    }
    if(area)area.steps.forEach(x=>step(x.color,x.count));else step();
    btn(inside,"Accent lighting",()=>{
      if(!confirm("Replace this group’s colors with warm white and Black / Off? Adjust the two bulb counts for lit and unlit spacing."))return;
      steps.replaceChildren();sequence.length=0;step("#ffdbac",1);step("#000000",3);update();
    });
    btn(inside,"Add color",()=>{step("#ffffff");update();});
    const remove=btn(inside,"Remove group",()=>{group.remove();update();});
    blocks.push({group,title,assignment,label,groupMotion,remove,checks,read:()=>({
      name:label.value.trim(),groups:scope.value==="whole"?[]:checks.flatMap((c,i)=>c.checked?[i]:[]),
      mode:+movement.value,speed:+pace.value,steps:sequence.filter(x=>x.p.isConnected).map(x=>x.read())})});
  }
  if(legacy){
    note(sequence,"Imported colors, segment lengths, assignments and per-area effects are preserved. Only the global settings below are edited.");
    more.hidden=true;
  }else if(saved)saved.areas.forEach(add);else add();
  function update(){
    if(!studio.isConnected)return;
    const id=++previewId;
    clearTimeout(timeout);stop();
    const whole=legacy||scope.value==="whole";
    independent.parentElement.hidden=whole;
    sharedMotion.hidden=!whole&&independent.checked;
    if(!legacy){
      continuous.parentElement.hidden=whole;
      more.hidden=whole;
      const active=activeBlocks();
      const assigned=new Set(active.flatMap(x=>x.read().groups));
      const used=groups.filter((_,i)=>whole||assigned.has(i));
      const available=groups.filter((_,i)=>!whole&&!assigned.has(i));
      coverage.textContent=whole?"Repeat this sequence across all installed bulbs.":(
        used.length+" assigned · "+used.reduce((n,z)=>n+bulbCount(z),0)+" bulbs. "+
        (available.length?"Unassigned (dark) · "+available.map(z=>z.name+" ("+bulbCount(z)+")").join(", "):"Every area assigned."));
      blocks.forEach(x=>{
        x.group.hidden=!active.includes(x);
        x.assignment.hidden=whole;
        x.remove.hidden=whole||active.length===1;
        x.groupMotion.hidden=!independent.checked;
        const data=x.read();
        x.title.textContent=whole?"Color sequence":data.name+" · "+data.groups.length+" areas";
        x.checks.forEach((c,i)=>{
          c.disabled=!c.checked&&assigned.has(i);
          c.parentElement.classList.toggle("taken",c.disabled);
          c.parentElement.classList.toggle("selected",c.checked);
          c.parentElement.title=c.disabled?"Assigned to another group":"";
        });
      });
    }
    ready=false;save.disabled=true;if(copy)copy.disabled=true;
    status.textContent="Checking your pattern…";budget.textContent=encoding.textContent="";
    const data=payload();
    lastRequest=JSON.stringify(data);
    timeout=setTimeout(async()=>{
      try{
        const result=await request({op:"preview",...data});
        if(id!==previewId||!studio.isConnected)return;
        const moves=result.motion||result.tracks?.some(t=>t.mode);
        const flash=result.motion===15||result.tracks?.some(t=>t.mode===15);
        play.hidden=reset.hidden=!moves||flash||result.builtin;
        play.textContent=playing?"Pause":"Play";
        canvas.hidden=!!result.builtin;
        if(!result.builtin){
          if(playing&&moves&&!flash)stop=animate(canvas,result,result.speed,result.brightness)||(()=>{});
          else draw(canvas,result.frame);
        }
        if(strip?.parentElement.open)drawStrip(result.frame);
        const on=result.frame.filter(Boolean).length;
        status.textContent=result.builtin?"Exact built-in preview unavailable.":result.frame.length+" bulbs · "+on+" lit · "+
          (result.frame.length-on)+" unlit"+(moves?" · Motion sketch only. Dark positions may move or vary by firmware.":"")+
          (flash?". Flashing disabled.":"")+(result.reason?" · "+result.reason:"");
        budget.textContent=result.builtin?"Built-in effect":(result.compatible?"Fits Edge":"Preview only · can still save")+" · "+result.segments+" / 30 segments";
        encoding.textContent=result.period?"Exact repeat length "+result.period+" bulbs · "+result.literalSegments+" segments without repeating.":"";
        preview.insertBefore(budget,status);
        ready=true;save.disabled=false;if(copy)copy.disabled=false;
      }catch(e){
        if(id!==previewId)return;
        canvas.hidden=play.hidden=reset.hidden=true;
        status.textContent=e.message;
      }
    },90);
  }
  registerCleanup(()=>{clearTimeout(timeout);stop();});
  studio.addEventListener("input",event=>{
    if(event.target.closest(".bulb-strip")||strip?.parentElement.contains(event.target)&&event.target.tagName==="INPUT")return;
    if(event.target!==name&&event.target!==category&&event.target!==shared)update();
  });
  update();
}
