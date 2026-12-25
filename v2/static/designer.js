"use strict";

// Placement, color and movement stay in the draft until Save. No controller requests.
function designer(source,variation){
  const identity=source&&state.record.identities[source];
  const saved=variation||(identity&&state.designs[identity]), old=source&&doc().presets[source];
  const legacy=Boolean(old&&!saved);
  const scheduled=source&&state.plan.rules.filter(r=>r.identity===identity);
  const studio=el(main,"div","","studio");
  const intro=panel(studio,source?"Edit "+source:"1 · Choose where to light");
  if(scheduled?.length)note(intro,"Used by "+scheduled.length+" schedule(s) · "+scheduled.map(r=>r.name||r.start+"–"+r.end).join(", ")+". Administrator edits to an active preset may immediately replace a manual override. Save a new preset to leave schedules unchanged.");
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
  let offset,strip,drawStrip;
  if(old?.Type!=="Builtin"){
    if(!legacy){
    offset=field(sequence,"Starting offset · shift right by bulbs",saved?.offset??0,"number");
    offset.min=0;offset.max=doc().zones.at(-1).End-1;
    note(sequence,"Offset wraps the pattern. Unchecked restarts at each selected range.");
    }
    const advanced=el(sequence,"details");
    el(advanced,"summary","Advanced · individual bulbs");
    note(advanced,"Edits change the starting pattern. Imported area effects must stay within coverage and cannot overlap another custom range. Movement can shift colors.");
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
  const brightness=rangeField(motion,"Brightness",saved?.brightness??old?.Brightness??(legacy?255:128));
  const independent=field(motion,"Animate groups independently · simulation only",saved?.independent??false,"checkbox");
  note(motion,"Physical groups share movement, speed and brightness. Moving colors may leave their assigned areas. Only Static fixes colors in place.");
  const sharedMotion=row(motion);
  const labels=["Static","Chase forward","Chase backward","Middle out","Outside in","Stars","Breath","Comet forward","Comet backward","Comet out","Comet in","Wave forward","Wave backward","Wave out","Wave in","Strobe · preview disabled","Solid fade"];
  const options=labels.map((n,i)=>[i,n]);
  const mode=select(sharedMotion,"Movement",old?.Type==="Builtin"?[[old.Mode,"Built-in "+old.Mode]]:options,Number(saved?.mode??old?.Mode??0));
  const speed=rangeField(sharedMotion,"Speed",saved?.speed??old?.Speed??(legacy?127:64));
  const preview=panel(studio,"Lighting preview");
  const canvas=el(preview,"canvas");
  canvas.setAttribute("aria-label","Simulation of your selected lighting");
  const status=note(preview,"");
  status.setAttribute("role","status");
  const views=houseViews(preview);
  const optionsBox=el(preview,"div");
  let focus=[];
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
  const save=btn(saveRow,source?"Save Changes":"Save preset",()=>submit(false),"accent");
  const copy=source&&btn(saveRow,"Save as New Preset",()=>submit(true));
  btn(saveRow,"Cancel",()=>render("Presets"));
  function editorData(){
    const overrides=[];
    for(const [id,c] of [...edits].sort(([a],[b])=>a-b)){
      const last=overrides.at(-1);
      if(last&&last[1]+1===id&&last[2]===c)last[1]=id;else overrides.push([id,id,c]);
    }
    if(legacy)return {name:source,definition:readDefinition(overrides)};
    const whole=scope.value==="whole";
    return {whole,offset:+offset.value,continuous:!!saved?.continuous,overrides,independent:!whole&&independent.checked,mode:+mode.value,speed:+speed.value,
      brightness:+brightness.value,areas:activeBlocks().map(x=>x.read())};
  }
  function activeBlocks(){
    const current=Array.from(areaList.children,node=>blocks.find(x=>x.group===node));
    return scope.value==="whole"?current.slice(0,1):current;
  }
  function payload(){
    return legacy?editorData():{draft:editorData()};
  }
  function submit(variation){
    if(!ready||JSON.stringify(payload())!==lastRequest)throw Error("Wait for the updated preview before saving.");
    const value=name.value.trim();
    if(!value)throw Error("Give your preset a name.");
    if(variation&&value===source)throw Error("Choose a new name for the variation.");
    if(!variation&&source!==value&&Object.hasOwn(doc().presets,value))throw Error("Choose a different preset name.");
    const confirmSchedule=!!scheduled?.length&&!variation;
    if(confirmSchedule&&!confirm("Update this shared preset in all "+scheduled.length+" schedules? An active window will change now and replace any manual override."))return;
    return send(source&&!variation?"edit":"create",{...payload(),name:value,source,confirmSchedule,
      category:category.value.trim(),shared:variation?false:shared.checked},"Presets");
  }
  function add(area){
    const group=el(areaList,"details");group.open=true;
    group.addEventListener("input",()=>{
      focus=checks.flatMap((c,i)=>c.checked?[i]:[]);
    });
    const title=el(group,"summary","Color sequence");
    const inside=panel(group);
    const assignment=el(inside,"div");
    const label=field(assignment,"Group name",area?.name||"Group "+(blocks.length+1));
    label.maxLength=64;
    const alignments=[["continuous","Continuous"],["restart","Restart at each zone"],["alternate","Alternate by zone"]];
    const previous=area?.alignment??(saved&&area&&!saved.continuous?"range":"continuous");
    if(previous==="range")alignments.push(["range","Original · restart at each area range"]);
    const alignment=select(assignment,"Pattern alignment",alignments,previous);
    const hint=note(assignment,"");
    const phase=field(assignment,"Group offset in bulbs",area?.offset??0,"number");
    function explain(){
      const solid=alignment.value==="alternate";
      phase.disabled=solid;
      hint.textContent=solid?"One color per selected physical zone in bulb order. Lengths and offsets are kept but ignored.":
        alignment.value==="restart"?"Repeat from the start of each physical zone.":
        alignment.value==="continuous"?"Continue across selected bulbs in physical order.":"Keep this design’s original range boundaries.";
    }
    alignment.addEventListener("change",explain);explain();
    phase.min=0;phase.max=size()-1;
    const shortcuts=row(assignment);
    const chips=el(assignment,"div","","chips");
    const checks=groups.map((z,i)=>field(chips,z.name+" · "+bulbCount(z),area?.groups?.includes(i),"checkbox"));
    const other=()=>new Set(activeBlocks().filter(x=>x.group!==group).flatMap(x=>x.read().groups));
    const choose=(indexes,remaining=false)=>{
      focus=indexes;const taken=other();
      checks.forEach((c,i)=>c.checked=!taken.has(i)&&(indexes.includes(i)||remaining&&!c.checked));
      update();
    };
    btn(shortcuts,"Select All",()=>choose(groups.map((_,i)=>i)));
    btn(shortcuts,"Clear All",()=>choose([]));
    btn(shortcuts,"Remaining Areas",()=>choose(checks.flatMap((c,i)=>c.checked?[i]:[]),true));
    const conflict=note(assignment,"");
    const resolve=row(assignment);
    function include(ids){
      const taken=other();
      const overlap=ids.filter(i=>taken.has(i));
      resolve.replaceChildren();conflict.textContent="";
      const adopt=move=>{
        for(const i of ids){
          if(taken.has(i)&&!move)continue;
          if(move)for(const x of activeBlocks())x.checks[i].checked=false;
          checks[i].checked=true;
        }
        focus=ids;resolve.replaceChildren();conflict.textContent="";update();
      };
      if(!overlap.length)return adopt(false);
      conflict.textContent="Already assigned: "+overlap.map(i=>groups[i].name).join(", ")+". Empty groups must be reassigned or removed.";
      btn(resolve,"Move to this group",()=>adopt(true));
      btn(resolve,"Add only unused areas",()=>adopt(false));
      btn(resolve,"Cancel assignment",()=>{resolve.replaceChildren();conflict.textContent="";});
    }
    for(const shortcut of state.shortcuts||[])btn(shortcuts,shortcut.name,()=>include(shortcut.groups));
    const takeover=el(assignment,"details");
    el(takeover,"summary","Move an assigned area here");
    const switchArea=select(takeover,"Move area",groups.map((z,i)=>[i,z.name]),0);
    switchArea.setAttribute("aria-label","Move area");
    btn(takeover,"Select area",()=>include([+switchArea.value]));
    const tools=row(assignment);
    btn(tools,"Duplicate group",()=>{
      const row=blocks.find(x=>x.group===group).read();
      add({...row,name:row.name.slice(0,50)+" copy",groups:[]});update();
      areaList.lastChild.scrollIntoView({block:"nearest"});
    });
    moveButtons(tools,group,update);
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
      moveButtons(r,p,update);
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
      ...(scope.value!=="whole"&&alignment.value!=="range"?{alignment:alignment.value}:{}),
      name:label.value.trim(),...(scope.value!=="whole"&&+phase.value?{offset:+phase.value}:{}),groups:scope.value==="whole"?[]:checks.flatMap((c,i)=>c.checked?[i]:[]),
      mode:+movement.value,speed:+pace.value,steps:Array.from(steps.children,p=>sequence.find(x=>x.p===p).read())})});
  }
  let readDefinition;
  if(legacy){
    more.hidden=true;
    readDefinition=importedEditor(areaList,old,groups,options,mode,speed,brightness,update);
  }else if(saved)saved.areas.forEach(add);else add();
  function update(){
    if(!studio.isConnected)return;
    const id=++previewId;
    clearTimeout(timeout);stop();
    const whole=legacy||scope.value==="whole";
    independent.parentElement.hidden=whole;
    sharedMotion.hidden=!whole&&independent.checked;
    if(!legacy){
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
    optionsBox.replaceChildren();ready=false;save.disabled=true;if(copy)copy.disabled=true;
    status.textContent="Checking your pattern…";budget.textContent=encoding.textContent="";
    let data;
    try{data=payload();}catch(e){status.textContent=e.message;return;}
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
        if(!result.builtin){
          views(result,legacy||data.draft.whole?[]:focus.length?focus:data.draft.areas.flatMap(a=>a.groups));
          alternatives(optionsBox,result,draft=>{
            areaList.replaceChildren();blocks.length=0;
            draft.areas.forEach(add);update();
          });
        }
        if(strip?.parentElement.open)drawStrip(result.frame);
        const on=result.frame.filter(Boolean).length;
        status.textContent=result.builtin?"Exact built-in preview unavailable.":result.frame.length+" bulbs · "+on+" lit · "+
          (result.frame.length-on)+" unlit"+(moves?" · Motion sketch only. Dark positions may move or vary by firmware.":"")+
          (flash?". Flashing disabled.":"")+(result.reason?" · "+result.reason:"");
        budget.textContent=result.builtin?"Built-in effect":(result.compatible?"Fits Edge":"Preview only · can still save")+" · "+result.segments+" / 30 segments";
        encoding.textContent=result.period?"Exact repeat length "+result.period+" bulbs · "+result.literalSegments+" segments without repeating.":"";
        preview.insertBefore(budget,status);
        ready=true;save.disabled=!!scheduled?.length&&(!state.admin||state.authority&&!state.automatic||!result.compatible||!shared.checked);if(copy)copy.disabled=false;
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
    if(event.target!==name&&event.target!==category)update();
  });
  update();
}

function moveButtons(parent,item,update){
  btn(parent,"Move up",()=>{
    if(item.previousElementSibling){item.parentNode.insertBefore(item,item.previousElementSibling);update();}
  });
  btn(parent,"Move down",()=>{
    if(item.nextElementSibling){item.parentNode.insertBefore(item.nextElementSibling,item);update();}
  });
}

// Edit the imported representation directly. Physical zone keys, dormant segments,
// section boundaries and named colors survive a round trip without quantization.
function importedEditor(root,old,groups,options,mode,speed,brightness,update){
  const rgb=c=>Object.hasOwn(state.namedColors,c)?hex(state.namedColors[c]):c;
  const original=(input,c)=>input.value.toLowerCase()===rgb(c).toLowerCase()?c:input.value;
  function setting(out,key,input,fallback){
    if(+input.value!==Number(out[key]??fallback))out[key]=+input.value;
  }
  function motion(out,m,s,b){
    setting(out,"Mode",m,0);setting(out,"Speed",s,127);setting(out,"Brightness",b,255);
  }
  if(old.Type==="Builtin"){
    note(root,"Built-in animation. The controller supplies its colors, so there are no editable color steps.");
    const length=field(root,"Pixel length",old.PixelLen,"number");
    const reverse=field(root,"Reverse direction",old.Reverse,"checkbox");
    return ()=>{
      const out={...old,Reverse:reverse.checked};
      setting(out,"PixelLen",length,1);motion(out,mode,speed,brightness);
      return out;
    };
  }
  function pattern(parent,base,sub=false){
    const steps=el(parent,"div");
    const byNode=new Map();
    const uniform=sub&&field(parent,"Bulbs per color",base.BulbsPerColor??1,"number");
    function add(c="#ffffff",n=1,disabled=false){
      const card=el(steps,"div","","color-step");
      const input=colorPicker(card,"Color",rgb(c),update);
      const actions=row(card);
      const count=!sub&&field(actions,"Bulbs per color",n,"number");
      const skip=!sub&&field(actions,"Disabled segment",disabled,"checkbox");
      moveButtons(actions,card,update);
      btn(actions,"Remove color",()=>{byNode.delete(card);card.remove();update();});
      byNode.set(card,()=>[original(input,c),sub?+uniform.value:+count.value,!sub&&skip.checked]);
    }
    base.Colors.forEach((c,i)=>add(c,...(base.Segments?.[i]||[base.BulbsPerColor??1,false])));
    btn(parent,"Add color",()=>{add();update();});
    return out=>{
      const values=Array.from(steps.children,node=>byNode.get(node)());
      out.Colors=values.map(v=>v[0]);
      if(sub)setting(out,"BulbsPerColor",uniform,1);
      else if(!base.Segments&&values.every(([,n,off])=>!off&&n===values[0][1])){
        if(values.length&&values[0][1]!==Number(base.BulbsPerColor??1))out.BulbsPerColor=values[0][1];
      }else{
        delete out.BulbsPerColor;
        out.Segments=values.map(([,n,off])=>[n,off]);
      }
    };
  }
  function ranges(parent,label,start){
    const box=el(parent,"details");
    el(box,"summary",label);
    const list=el(box,"div");
    const read=()=>Array.from(list.children,node=>Array.from(node.querySelectorAll("input"),x=>+x.value));
    function add(a,b){
      const r=row(list);
      field(r,"First house bulb",a,"number");field(r,"Last house bulb",b,"number");
      btn(r,"Remove range",()=>{r.remove();update();});
    }
    start.forEach(([a,b])=>add(a,b));
    const controls=row(box);
    btn(controls,"Add range",()=>{add(1,1);update();});
    const group=select(controls,"Area",groups.map((g,i)=>[i,g.name]),0);
    btn(controls,"Add area",()=>{for(const [a,b] of groups[+group.value].ranges)add(a,b);update();});
    return read;
  }
  function effect(parent,base){
    const colors=pattern(parent,base,true);
    const m=select(parent,"Area motion",options,Number(base.Mode??0));
    const s=rangeField(parent,"Area speed",base.Speed??127);
    const b=rangeField(parent,"Area brightness",base.Brightness??255);
    return ()=>{
      const out={...base};colors(out);motion(out,m,s,b);return out;
    };
  }
  const limit=field(root,"Restrict to selected ranges",!!old.Targets,"checkbox");
  const targets=ranges(root,"Coverage · edit bulb ranges and areas",old.Targets||[]);
  targetsBox();
  function targetsBox(){limit.parentElement.nextElementSibling.hidden=!limit.checked;}
  limit.addEventListener("input",targetsBox);
  const colors=!old.Zones&&pattern(root,old);
  const zonesRead=[],effects=[];
  for(const [key,c] of Object.entries(old.Zones||{})){
    const zone=doc().zones[Number(key)-1];
    const box=el(root,"details");
    const label=el(box,"summary",zone.Name+" · "+zone.Start+"–"+zone.End+" · "+c);
    const input=colorPicker(box,"Zone color",rgb(c),update);
    zonesRead.push(()=>[key,original(input,c)]);
    input.addEventListener("input",()=>label.textContent=zone.Name+" · "+zone.Start+"–"+zone.End+" · "+input.value);
    btn(box,"Add area pattern",()=>{addSection({ranges:[[zone.Start,zone.End]],effect:{Colors:[input.value]}});update();});
  }
  if(old.Zones)note(root,"Each base color spans its physical zone. Add an area pattern for multiple colors. Area effects override base colors.");
  for(const [key,base] of Object.entries(old.ZoneEffects||{})){
    const box=el(root,"details");el(box,"summary","Area effect · "+doc().zones[+key-1].Name);
    const zone=select(box,"Assigned zone",doc().zones.map((z,i)=>[i+1,z.Name]),Number(key));
    const read=effect(box,base);
    btn(box,"Remove area effect",()=>{box.remove();update();});
    effects.push({box,read:()=>[+zone.value===+key?key:zone.value,read()]});
  }
  const list=el(root,"div"),sections=[];
  function addSection(section){
    const box=el(list,"details");box.open=true;
    el(box,"summary","Custom area · "+section.ranges.map(([a,b])=>a===b?a:a+"–"+b).join(", "));
    const read=ranges(box,"Edit assigned bulbs",section.ranges);
    const settings=effect(box,section.effect);
    btn(box,"Remove custom area",()=>{box.remove();update();});
    sections.push({box,read:()=>({ranges:read(),effect:settings()})});
  }
  for(const section of old.Sections||[])addSection(section);
  for(const item of state.shortcuts||[])btn(root,"Add "+item.name,()=>{
    const ranges=item.groups.flatMap(i=>groups[i].ranges).sort((a,b)=>a[0]-b[0]);
    addSection({ranges,effect:{Colors:["#ffffff"]}});update();
  });
  const chooser=select(root,"New pattern area",groups.map((g,i)=>[i,g.name]),0);
  btn(root,"Add group",()=>{addSection({ranges:groups[+chooser.value].ranges,effect:{Colors:["#ffffff"]}});update();});
  note(root,"Saved bulb edits appear as custom areas. Edit their ranges or remove them to reveal the underlying pattern.");
  return overrides=>{
    const out={...old};
    motion(out,mode,speed,brightness);
    if(colors)colors(out);
    if(old.Zones)out.Zones=Object.fromEntries(zonesRead.map(read=>read()));
    if(old.ZoneEffects){
      const entries=effects.filter(x=>x.box.isConnected).map(x=>x.read());
      if(new Set(entries.map(([k])=>+k)).size!==entries.length)throw Error("Select distinct zones for each effect.");
      out.ZoneEffects=Object.fromEntries(entries);
    }
    if(limit.checked)out.Targets=targets();else delete out.Targets;
    const active=sections.filter(x=>x.box.isConnected).map(x=>x.read());
    for(const [a,b,c] of overrides)active.push({ranges:[[a,b]],effect:{Colors:[c]}});
    if(active.length||old.Sections)out.Sections=active;
    return out;
  };
}
