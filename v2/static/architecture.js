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
  note(anchorBox,"Choose a mapped photograph and tap a bulb, or enter its number. Photo positions are estimates. For a gap, select the lower bulb number. Check the highlighted location before saving.");
  const picker=select(anchorBox,"Anchor photograph",[["","Numbers only"],...state.photos.map((p,i)=>[i,p.name])],"");
  const cv=document.createElement("canvas");
  cv.setAttribute("aria-label","Select an anchor on the roof");
  const editor=row(anchorBox);
  const anchorName=field(editor,"Anchor name","Peak "+(saved.length+1));
  const id=number(editor,"Anchor bulb",1,size,1);
  const gap=field(editor,"Between this bulb and next",false,"checkbox");
  const priority=select(editor,"Peak priority",[["high","High"],["normal","Normal"],["low","Low"]],"normal");
  const feedback=note(anchorBox,"");
  let backdrop,pts=new Map(),loading=0,edit=null;
  const anchors=structuredClone(saved);
  const detail=el(anchorBox,"div","","row");
  detail.setAttribute("aria-label","Nearby mapped bulbs");
  const pending=note(anchorBox,"");
  pending.setAttribute("role","status");
  const at=()=>2*id.valueAsNumber+Number(gap.checked);
  function mark(){
    const k=at(),n=Math.floor(k/2);
    const zone=layout.find(z=>n>=z.Start&&n<=z.End);
    feedback.textContent=!zone||k>size*2?"Check bulb position.":position(k)+" · "+zone.Name;
    detail.replaceChildren();
    if(!backdrop)return;
    for(let i=n-2;i<=n+3;i++){
      if(!pts.has(i))continue;
      const active=i===n||gap.checked&&i===n+1;
      btn(detail,String(i),()=>{id.value=i;mark();},active?"accent":"");
      if(i===n&&gap.checked&&pts.has(n+1))el(detail,"strong","◆");
    }
    draw(cv,Array(size).fill(0xaaaaaa),zones(),0,backdrop);
    const ctx=cv.getContext("2d");
    function ring(key,color){
      const a=pts.get(Math.floor(key/2)),b=pts.get(Math.ceil(key/2));
      if(!a||!b)return false;
      ctx.beginPath();ctx.arc((a[0]+b[0])*cv.width/2,(a[1]+b[1])*cv.height/2,9,0,Math.PI*2);
      ctx.strokeStyle=color;ctx.lineWidth=3;ctx.stroke();return true;
    }
    // Highlight the local neighborhood without covering the entire roof in labels.
    ctx.font="bold 19px sans-serif";
    ctx.textAlign="center";
    for(let bulb=n-2;bulb<=n+3;bulb++){
      const pt=pts.get(bulb);
      if(!pt)continue;
      const x=pt[0]*cv.width,y=pt[1]*cv.height;
      const tx=Math.max(24,Math.min(cv.width-24,x+(bulb===n?-18:bulb===n+1?18:0)));
      const ty=Math.max(21,Math.min(cv.height-5,y+(bulb%2?32:-23)));
      ctx.fillStyle="#061124";ctx.fillRect(tx-24,ty-19,48,24);
      ctx.fillStyle=bulb===n||gap.checked&&bulb===n+1?"#00ffbc":"white";
      ctx.fillText(String(bulb),tx,ty);
    }
    anchors.forEach(a=>ring(a.at,"#ffd464"));
    if(gap.checked&&pts.has(n)&&pts.has(n+1)){
      ring(n*2,"white");ring(n*2+2,"white");
    }
    if(!ring(k,"#00ffbc"))feedback.textContent+=" · Not mapped in this photograph";
  }
  picker.onchange=async()=>{
    const requestId=++loading;
    cv.remove();pts.clear();backdrop=null;
    mark();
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
  for(const delta of [-1,1])btn(editor,delta<0?"Previous bulb":"Next bulb",()=>{
    id.value=Math.max(1,Math.min(size-Number(gap.checked),+id.value+delta));mark();
  });
  const add=btn(anchorBox,"Add anchor",()=>{
    const name=anchorName.value.trim();
    if(!name||!id.reportValidity()||at()>size*2)throw Error("Enter a name and valid bulb or gap.");
    if(anchors.some(a=>a!==edit&&a.at===at()))throw Error("This location already has an anchor.");
    if(edit)Object.assign(edit,{name,at:at(),priority:priority.value});else anchors.push({name,at:at(),priority:priority.value});
    reset();
  });
  const list=el(anchorBox,"div");
  function reset(){
    pending.textContent=JSON.stringify(anchors)===JSON.stringify(saved)?"Household anchors saved · "+saved.length:"Unsaved anchor changes · Save household anchors before designing.";
    priority.value="normal";
    edit=null;add.textContent="Add anchor";anchorName.value="Peak "+(anchors.length+1);
    list.replaceChildren();mark();
    for(const a of anchors){
      const r=row(list);
      btn(r,a.name+" · "+position(a.at)+" · "+(a.priority||"normal"),()=>{
        edit=a;priority.value=a.priority||"normal";anchorName.value=a.name;id.value=Math.floor(a.at/2);gap.checked=!!(a.at%2);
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
    const mode=select(form,"Pattern layout",[["continuous","Continuous"],["zone","Restart at each zone"],["peak","Peak aligned"],["optimized","Optimized peak alignment"]],spec.alignment);
    const master=number(form,"Master brightness %",spec.master,100);
    const reference=note(form,"");
    let frozen=spec.anchors;
    function describe(){reference.textContent="Pattern anchors · "+(frozen.map(a=>a.name+" ("+a.at/2+")").join(", ")||"None saved");}
    describe();
    btn(form,"Use current household anchors",()=>{frozen=saved;describe();invalidate();});
    note(form,"Exact Peak aligned centers the first color. An extra center bulb is added when needed for symmetry. Intermediate colors mirror on both sides. The final color fills the adjustable spacing.");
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
    let ticket=0,verified,choice=spec.choice;
    const tools=el(body,"div");
    const candidates=el(body,"div");
    const describeChoice=c=>c==="exact"?"Exact peak spacing":("Phase "+c.phase+" · final color runs "+c.gaps.join(", ")+(c.extra?" · widen first "+c.extra+" accent(s) by one":""));
    function alignment(parent,rows){
      for(const a of rows){
        const name=frozen.find(x=>x.at===a.at).name;
        note(parent,name+" · "+position(a.at)+" · "+a.priority+" · "+a.left+" left / "+a.right+
          " right · target "+a.target+" each · "+(!a.error?"Aligned":a.center?"Off center":"Center missed"));
      }
    }
    note(tools,"Optimized mode keeps the palette order for repeating motifs. Searches static rotations, exact placement and repeating motifs with up to 15 accents. Last color varies by up to 4 bulbs in motifs. Ranked by weighted peak error, spacing deviation, then segments. Limited search, no guarantee of optimality.");
    btn(tools,"Find compatible patterns",async()=>{
      invalidate();
      const draft=read(),t=ticket;
      status.textContent="Comparing patterns…";
      let result;
      try{result=await request({op:"preview",draft,optimize:true});}
      catch(e){if(t===ticket)status.textContent=e.message;return;}
      if(t!==ticket||!tools.isConnected)return;
      status.textContent=(result.options.length?"Select an option, then preview before saving.":"No compatible pattern found. Try fewer overrides or longer runs.")+
        " Tested "+result.tested+" candidates · limit "+result.limit+".";
      result.options.forEach((option,i)=>{
        const card=panel(candidates,"Option "+(i+1)+" · "+option.segments+" of 30 segments");
        note(card,describeChoice(option.choice));
        note(card,"Weighted error "+option.loss+" · average spacing change "+option.deviation+" bulbs");
        alignment(card,option.alignment);
        stripView(card,option.frame);
        btn(card,"Select option "+(i+1),()=>{
          invalidate(true);choice=option.choice;
          status.textContent="Selected option "+(i+1)+" · "+describeChoice(choice)+". Preview before saving.";
        });
      });
    });
    tools.hidden=mode.value!=="optimized";
    function stripView(parent,frame){
      const strip=el(parent,"canvas");strip.setAttribute("aria-label","Complete architectural pattern");
      draw(strip,frame,zones(),0,null);
      if(mode.value==="optimized"||mode.value==="peak"){
        const ctx=strip.getContext("2d");
        ctx.strokeStyle="#00ffbc";ctx.lineWidth=2;
        for(const {at} of frozen){
          for(const bulb of new Set([Math.floor(at/2),Math.ceil(at/2)])){
            const i=bulb-1;
            ctx.strokeRect(i%32*25+2,Math.floor(i/32)*25+4,22,22);
          }
        }
      }
    }
    const status=note(body,"Preview to check the pattern before saving.");
    status.setAttribute("role","status");
    const output=el(body,"div"),actions=row(body);
    function invalidate(keep=false){
      tools.hidden=mode.value!=="optimized";
      if(keep!==true){choice=null;candidates.replaceChildren();}
      ticket++;verified=null;output.replaceChildren();status.textContent="Preview your changes.";
      for(const button of saves)button.disabled=true;
    }
    form.oninput=form.onchange=e=>{
      // Titles and categories do not change the calculation.
      if(e.target!==name&&e.target!==category)invalidate();
    };
    function read(){
      for(const i of form.querySelectorAll("input"))if(!i.reportValidity())throw Error("Check your settings.");
      const rows=p=>Array.from(p.children,c=>c.read());
      return {whole:true,architecture:{version:1,master:+master.value,alignment:mode.value,
        ...(mode.value==="optimized"&&choice?{choice}:{}),anchors:frozen,zones:inputs.map(i=>+i.value),palette:rows(palette),bulbs:rows(bulbs)}};
    }
    btn(actions,"Preview complete pattern",async()=>{
      invalidate(true);
      if(mode.value==="optimized"&&!choice)throw Error("Find compatible patterns and select an option first.");
      const t=ticket,draft=read(),data=await request({op:"preview",draft});
      if(t!==ticket||!actions.isConnected)return;
      status.textContent=data.frame.length+" bulbs · "+data.segments+" of 30 segments · "+
        (data.compatible?"Static · fits Edge":"Preview only · "+data.reason)+
        (data.expanded.length?" · Extra center bulb at "+data.expanded.join(", "):"");
      if(data.alignment){
        note(output,describeChoice(choice));
        alignment(output,data.alignment);
      }
      stripView(output,data.frame);
      const details=el(output,"details");el(details,"summary","Inspect calculated colors");
      const inspect=number(details,"Inspect bulb",1,size,1),value=note(details,"");
      inspect.oninput=()=>{const i=+inspect.value-1;value.textContent=data.frame[i]===undefined?"":hex(data.baseFrame[i])+" · with master "+hex(data.frame[i]);};
      inspect.oninput();
      houseViews(output)(data,[]);
      verified=JSON.stringify(draft);
      for(const button of saves)button.disabled=false;
    },"accent");
    if(choice)status.textContent="Saved selection · "+describeChoice(choice)+". Preview to inspect.";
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
