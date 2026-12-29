"use strict";
let architecturalSource=null;

function architecturalSettings(parent){
  const root=settingsSection(parent,"Architectural lighting");
  const layout=[...doc().zones].sort((a,b)=>a.Zone-b.Zone), size=Number(layout.at(-1).End);
  const saved=state.roofAnchors||[];
  const source=architecturalSource;
  architecturalSource=null;
  function number(p,label,value,max,min=0){
    const i=field(p,label,value,"number");
    i.min=min;i.max=max;i.step=1;i.required=true;
    return i;
  }
  function position(at){
    return at%2?"Between "+Math.floor(at/2)+" and "+Math.ceil(at/2):"Bulb "+at/2;
  }
  const anchorBox=el(root,"details");
  el(anchorBox,"summary","Roof anchors · "+saved.length+" saved");
  note(anchorBox,"Choose a mapped photograph and tap a bulb, or enter its number. The gap option uses the next physical bulb. Check the highlighted location before saving.");
  const picker=select(anchorBox,"Anchor photograph",[["","Numbers only"],...state.photos.map((p,i)=>[i,p.name])],"");
  const cv=document.createElement("canvas");
  cv.setAttribute("aria-label","Select an anchor on the roof");
  const editor=row(anchorBox);
  const anchorName=field(editor,"Anchor name","Peak "+(saved.length+1));
  const id=number(editor,"Anchor bulb",1,size,1);
  const gap=field(editor,"Between this bulb and next",false,"checkbox");
  const feedback=note(anchorBox,"");
  let backdrop,pts=new Map(),loading=0,edit=null;
  const anchors=structuredClone(saved);
  const at=()=>2*id.valueAsNumber+Number(gap.checked);
  function mark(){
    const k=at(),n=Math.floor(k/2);
    const zone=layout.find(z=>n>=z.Start&&n<=z.End);
    feedback.textContent=!zone||k>size*2?"Check bulb position.":position(k)+" · "+zone.Name;
    if(!backdrop)return;
    draw(cv,Array(size).fill(0xaaaaaa),zones(),0,backdrop);
    const ctx=cv.getContext("2d");
    function ring(key,color){
      const a=pts.get(Math.floor(key/2)),b=pts.get(Math.ceil(key/2));
      if(!a||!b)return false;
      ctx.beginPath();ctx.arc((a[0]+b[0])*cv.width/2,(a[1]+b[1])*cv.height/2,9,0,Math.PI*2);
      ctx.strokeStyle=color;ctx.lineWidth=3;ctx.stroke();return true;
    }
    anchors.forEach(a=>ring(a.at,"#ffd464"));
    if(!ring(k,"#00ffbc"))feedback.textContent+=" · Not mapped in this photograph";
  }
  picker.onchange=async()=>{
    const requestId=++loading;
    cv.remove();pts.clear();backdrop=null;
    if(!picker.value)return;
    try{
      const img=await readImage(+picker.value);
      if(requestId!==loading||!root.isConnected)return;
      backdrop=img;
      mappedBulbs(zones(),img,(x,y,i)=>pts.set(i+1,[x,y]));
      anchorBox.insertBefore(cv,editor);mark();
    }catch{error("Could not load anchor photograph.");}
  };
  cv.onclick=e=>{
    const r=cv.getBoundingClientRect();
    let best=24;
    for(const [bulb,[x,y]] of pts){
      const d=Math.hypot(e.clientX-r.left-x*r.width,e.clientY-r.top-y*r.height);
      if(d<best){id.value=bulb;best=d;}
    }
    mark();
  };
  id.oninput=gap.onchange=mark;
  const add=btn(anchorBox,"Add anchor",()=>{
    const name=anchorName.value.trim();
    if(!name||!id.reportValidity()||at()>size*2)throw Error("Enter a name and valid bulb or gap.");
    if(anchors.some(a=>a!==edit&&a.at===at()))throw Error("This location already has an anchor.");
    if(edit)Object.assign(edit,{name,at:at()});else anchors.push({name,at:at()});
    reset();
  });
  const list=el(anchorBox,"div");
  function reset(){
    edit=null;add.textContent="Add anchor";anchorName.value="Peak "+(anchors.length+1);
    list.replaceChildren();mark();
    for(const a of anchors){
      const r=row(list);
      btn(r,a.name+" · "+position(a.at),()=>{
        edit=a;anchorName.value=a.name;id.value=Math.floor(a.at/2);gap.checked=!!(a.at%2);
        add.textContent="Update anchor";mark();
      });
      btn(r,"Remove",()=>{anchors.splice(anchors.indexOf(a),1);reset();});
    }
  }
  reset();
  btn(anchorBox,"Save household anchors",()=>{
    if(edit)throw Error("Update the selected anchor first.");
    if(confirm("Save these household anchors? Saved presets keep their previous lighting. Unsaved pattern edits will be cleared."))
      return send("settings.anchors",{anchors,confirm:true});
  },"accent");
  const examples=row(root),body=el(root,"div");
  function example(name,colors){
    btn(examples,name,()=>build(null,name,{version:1,alignment:saved.length?"peak":"continuous",
      master:100,palette:colors.map(([color,count,level])=>({color,count,level})),
      anchors:saved,zones:layout.map(()=>100),bulbs:[]}));
  }
  example("Christmas Classic",[["#ff0000",6,100],["#00ff00",6,100]]);
  example("Architectural Glow",[["#ff961e",1,90],["#8c78ff",2,35]]);
  note(root,"Choose a starting pattern above. Reopen saved designs with Edit in Presets.");
  function build(original,title,spec){
    body.replaceChildren();
    const form=el(body,"div");
    const name=field(form,"Architectural preset name",title);
    const category=field(form,"Category",original?doc().presets[original].Category||"":title==="Christmas Classic"?"Christmas":"Architectural");
    const mode=select(form,"Pattern layout",[["continuous","Continuous"],["zone","Restart at each zone"],["peak","Peak aligned"]],spec.alignment);
    const master=number(form,"Master brightness %",spec.master,100);
    const reference=note(form,"");
    let frozen=spec.anchors;
    function describe(){reference.textContent="Pattern anchors · "+(frozen.map(a=>a.name+" ("+a.at/2+")").join(", ")||"None saved");}
    describe();
    btn(form,"Use current household anchors",()=>{frozen=saved;describe();invalidate();});
    note(form,"Peak alignment centers the first color. An extra center bulb is added when needed for symmetry. Intermediate colors mirror on both sides. The final color fills the adjustable spacing.");
    const palette=el(form,"div");
    function step(c){
      const r=row(palette);
      const color=field(r,"Color",c.color,"color");
      const count=number(r,"Bulbs",c.count,60,1);
      const level=number(r,"Color %",c.level,100);
      r.read=()=>({color:color.value,count:+count.value,level:+level.value});
      btn(r,"Remove color",()=>{r.remove();invalidate();});
    }
    spec.palette.forEach(step);
    btn(form,"Add color",()=>{step({color:"#ffffff",count:1,level:100});invalidate();});
    const levels=el(form,"details");el(levels,"summary","Physical zone brightness");
    const inputs=layout.map((z,i)=>number(levels,z.Zone+" · "+z.Name+" %",spec.zones[i],100));
    const bulbs=el(form,"div");
    function override(b){
      const r=row(bulbs),n=number(r,"Bulb number",b.id,size,1);
      const replace=field(r,"Replace color",!!b.color,"checkbox"),color=field(r,"Bulb color",b.color||"#ffffff","color");
      const level=number(r,"Bulb %",b.level,100);
      r.read=()=>({id:+n.value,color:replace.checked?color.value:null,level:+level.value});
      btn(r,"Remove override",()=>{r.remove();invalidate();});
    }
    spec.bulbs.forEach(override);
    btn(form,"Add bulb override",()=>{override({id:1,level:100});invalidate();});
    note(form,"Local brightness percentages multiply. A replacement color retains the pattern’s brightness levels.");
    let ticket=0,verified;
    const status=note(body,"Preview to check the pattern before saving.");
    status.setAttribute("role","status");
    const output=el(body,"div"),actions=row(body);
    function invalidate(){
      ticket++;verified=null;output.replaceChildren();status.textContent="Preview your changes.";
      for(const button of saves)button.disabled=true;
    }
    form.oninput=form.onchange=invalidate;
    function read(){
      for(const i of form.querySelectorAll("input"))if(!i.reportValidity())throw Error("Check your settings.");
      const rows=p=>Array.from(p.children,c=>c.read());
      return {whole:true,architecture:{version:1,master:+master.value,alignment:mode.value,
        anchors:frozen,zones:inputs.map(i=>+i.value),palette:rows(palette),bulbs:rows(bulbs)}};
    }
    btn(actions,"Preview complete pattern",async()=>{
      invalidate();
      const t=ticket,draft=read(),data=await request({op:"preview",draft});
      if(t!==ticket||!actions.isConnected)return;
      status.textContent=data.frame.length+" bulbs · "+data.segments+" of 30 segments · "+
        (data.compatible?"Static · fits Edge":"Preview only · "+data.reason)+
        (data.expanded.length?" · Extra center bulb at "+data.expanded.join(", "):"");
      const strip=el(output,"canvas");strip.setAttribute("aria-label","Complete architectural pattern");
      draw(strip,data.frame,zones(),0,null);
      const details=el(output,"details");el(details,"summary","Inspect calculated colors");
      const inspect=number(details,"Inspect bulb",1,size,1),value=note(details,"");
      inspect.oninput=()=>{const i=+inspect.value-1;value.textContent=data.frame[i]===undefined?"":hex(data.baseFrame[i])+" · with master "+hex(data.frame[i]);};
      inspect.oninput();
      houseViews(output)(data,[]);
      verified=JSON.stringify(draft);
      for(const button of saves)button.disabled=false;
    },"accent");
    function save(edit){
      const draft=read(),value=name.value.trim();
      if(!verified||verified!==JSON.stringify(draft))throw Error("Preview your changes first.");
      if(!value||(!edit&&Object.hasOwn(doc().presets,value)))throw Error("Choose a new name.");
      if(edit&&state.plan.rules.some(r=>r.identity===state.record.identities[original]))
        throw Error("This preset is scheduled. Save a new copy and change the schedule separately.");
      return send(edit?"edit":"create",{name:value,source:edit?original:null,category:category.value.trim(),draft,
        shared:edit?!state.private[state.record.identities[original]]:true},"Presets");
    }
    const saves=[btn(actions,"Save new shared preset",()=>save(false))];
    if(original)saves.push(btn(actions,"Save changes",()=>save(true)));
    saves.forEach(b=>b.disabled=true);
  }
  if(source)build(source,source,state.designs[state.record.identities[source]].architecture);
}
