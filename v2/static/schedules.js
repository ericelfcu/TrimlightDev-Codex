"use strict";

// Event dates belong to the household even on a phone in a different time zone.
function scheduleClock(value) {
  const [hour,minute]=value.split(":");
  return ((Number(hour)%12)||12)+":"+minute+" "+(Number(hour)<12?"AM":"PM");
}

function scheduleBoundary(rule,key) {
  const solar=rule[key+"Solar"];
  if(!solar)return scheduleClock(rule[key]);
  const offset=rule[key+"Offset"]||0;
  return solar[0].toUpperCase()+solar.slice(1)+(offset?" "+(offset>0?"+":"−")+Math.abs(offset)+" min":"");
}

function scheduleSummary(parent) {
  if(state.scheduler){
    const s=state.scheduler;
    el(parent,"strong","Scheduling · "+s.health+" · "+s.enabled+" enabled");
    const windowRule=s.winner&&state.plan.rules[s.winner.number-1];
    note(parent,windowRule?(s.authorized?"Current window · ":"Planned window · ")+
      (windowRule.name||title(windowRule.identity)):"No current window");
    if(s.next)note(parent,"Next "+(s.health==="Active"?"":"planned ")+(state.next.identity==="off"?"Off":title(state.next.identity))+" · "+formatTime(s.next.time));
    else note(parent,"No upcoming change in the forecast");
    if(s.override)note(parent,"Manual override"+(s.overrideUntil?" until "+formatTime(s.overrideUntil):" · no upcoming boundary"));
    if(s.retryAt)note(parent,"Next automatic check · "+formatTime(s.retryAt*1000));
    if(s.pending)note(parent,"Unconfirmed "+s.pending.toLowerCase()+" command. Check the lights.");
    return;
  }
  if(state.authority){
    note(parent,"Current schedule · "+(state.activeWindow||title(state.currentRule))+(state.manual?" · overridden":""));
  }
  const enabled=state.plan.rules.filter(r=>r.enabled).length;
  const nextEvent=state.next;
  if(!enabled)note(parent,"No enabled app schedules.");
  else if(nextEvent){
    const when=formatTime(nextEvent.time);
    const action=nextEvent.identity==="off"?"Turn lights off":"Start "+title(nextEvent.identity);
    el(parent,"h3",(state.authority?"":"Paused · ")+action+" · "+when);
    if(state.authority&&state.manual)note(parent,"Manual override lasts until "+when+".");
  }else note(parent,"No scheduled change in the next 370 days.");
  if(!state.authority)note(parent,"Automation is paused. Scheduled actions, including Off, will not run.");
}

function scheduleCalendar(parent){
  const zone=state.plan.zone;
  const now=new Date(state.scheduleNow||Date.now());
  let friendly=zone;
  try {
    friendly=new Intl.DateTimeFormat("en-US",{timeZone:zone,timeZoneName:"longGeneric"})
      .formatToParts(now).find(p=>p.type==="timeZoneName").value;
  }catch { /* A browser may lack localized generic time zone names. */ }
  const box=panel(parent,"Next seven days");
  note(box,(friendly===zone?zone:friendly+" · "+zone)+(state.authority?"":" · Forecast only"));
  note(box,"Scheduled windows show local start and end times. Changes below them reflect priority and include only upcoming actions.");
  const calendar=el(box,"div","","schedule-week");
  const ymd=state.scheduleNow?.slice(0,10)||now.toISOString().slice(0,10);
  const day=new Date(ymd+"T12:00:00Z");
  const shortDay=new Intl.DateTimeFormat("en-US",{weekday:"short",day:"numeric",month:"short",timeZone:"UTC"});
  for(let i=0;i<7;i++){
    const tile=el(calendar,"div","","schedule-day");
    const label=shortDay.format(day);
    el(tile,"b",i===0?"Today":label);
    const key=day.toISOString().slice(0,10);
    const items=(state.weekEvents||[]).filter(event=>event.time.slice(0,10)===key);
    const windows=(state.weekWindows||[]).filter(w=>w.start.slice(0,10)===key);
    if(!items.length&&!windows.length)el(tile,"span","—");
    for(const w of windows){
      const rule=state.plan.rules[w.index],line=el(tile,"div","","window-times");
      el(line,"strong",rule.name||title(rule.identity));
      const next=w.end.slice(0,10)!==key?" · "+shortDay.format(new Date(w.end.slice(0,10)+"T12:00:00Z")):"";
      el(line,"div",w.skipped?"Skipped · no duration":scheduleClock(w.start.slice(11,16))+" – "+scheduleClock(w.end.slice(11,16))+next);
    }
    for(const event of items){
      const item=el(tile,"div","",event.identity==="off"?"schedule-end":"schedule-start");
      el(item,"time",scheduleClock(event.time.slice(11,16))).dateTime=event.time;
      el(item,"span",event.identity==="off"?"Off":event.name||title(event.identity));
    }
    day.setUTCDate(day.getUTCDate()+1);
  }
}

function primaryControls(card,total){
  const t=state.timers;
  if(!state.admin||!t||!state.piScheduler||t.managed||t.pending||t.changed.length)return;
  if(location.hostname.endsWith(".ts.net")){note(card,"Use local HTTPS for ownership changes. You can pause here.");return;}
  if(!t.primary){note(card,"Designate the Pi once from its console before enabling application scheduling.");return;}
  if(state.production){
    if(!state.authority&&!state.scheduleFault&&!state.pending){
      btn(card,"Use application schedules",()=>{
        if(confirm("Use all enabled windows, including any active now? Remove temporary test windows first. Native rules stay stored and may still run in Timer."))
          return send("automatic",{confirm:true});
      },"accent");
    }
    if(state.automatic)note(card,"Changing the current window immediately updates lighting and replaces a manual override.");
    const details=el(card,"details");el(details,"summary","Advanced scheduling and diagnostics");
    card=details;
  }
  btn(card,"Review controller for scheduling",()=>send("review"));
  if(!state.ready||!t.current||state.pending){note(card,"Review playback and resolve pending commands first.");return;}
  const timers=t.current.calendar.length||t.current.daily.some(r=>r.enable);
  if(!state.authority){
    if(state.scheduleFault)btn(card,"Acknowledge reviewed alert",()=>{
      if(confirm("I reviewed the controller and checked the actual lights. Clear the old alert and remain paused?"))return send("ackFault",{confirm:true});
    });
    const pair=state.weekEvents.slice(0,2);
    note(card,"Supervised test · one start and Off only. Start 2–5 minutes from now and finish within 14 minutes. Keep five minutes clear of native boundaries on both sides of the 15-minute test. No native calendar entries.");
    if(pair.length===2&&pair[0].identity!=="off"&&pair[1].identity==="off"){
      const summary=title(pair[0].identity)+" · "+formatTime(pair[0].time)+" → Off "+formatTime(pair[1].time);
      note(card,summary);
      btn(card,"Start supervised test",()=>{
        const handoff=prompt(summary+"\nOne physical window only. Stay present. Pause, restart or failure cancels automatic Off. No permanent approval. Type SUPERVISE ONCE");
        if(handoff==="SUPERVISE ONCE")return send("supervise",{handoff,confirm:true,times:pair.map(x=>x.time)});
      }).disabled=!state.verified||!!t.current.calendar.length||!!state.scheduleFault;
    }else note(card,"Add a short schedule with Off as its next end, then refresh.");
    if(!state.production){
    el(card,"h3","Unattended operation");
    note(card,"Next boundaries can leave Native Timer automatically. No native rules are edited. Check "+state.plan.zone+" and the forecast first.");
    if(timers)note(card,"Native rules present. First observe Manual and Off through native start and stop times. If either mode permits native changes, leave scheduling paused.");
    btn(card,t.isolated?"Resume Application Scheduling":"Enable Application Scheduling",()=>{
      const phrase=timers?"ISOLATION VERIFIED":"PI OWNS LIGHTS";
      const handoff=prompt("Approve future physical actions after restart, including automatic takeover from Timer. "+
        (timers?"Confirm you observed both Manual and Off suppress native events. ":"")+"Stop other writers. Type "+phrase);
      if(handoff===phrase)return send("primary",{confirm:true,handoff});
    },"accent").disabled=!total||!state.verified;
    }
  }
  if(t.isolated)btn(card,"Return to Native Timer",()=>{
    if(confirm("Release application scheduling and switch to Native Timer? Rules may turn lights on or off immediately. Activating a preset can restore application scheduling."))
      return send("returnTimer",{confirm:true});
  });
}

function nativeWizard(root,total){
  const t=state.timers;
  const details=el(root,"details");
  details.open=!!(t.checksum&&!t.isolated||t.pending||t.managed);
  el(details,"summary","Advanced · Native schedule details and optional flag trials");
  const box=panel(details,"Native schedules & handoff");
  const modes=["Off","Manual","Native Timer"];
  el(box,"strong",state.ownership+" · "+(modes[state.playback?.mode]||"Review needed"));
  note(box,"1 · Review the controller on your home network. Last schedule read: "+(t.at?new Date(t.at).toLocaleString():"none")+". Timezone: "+state.plan.zone+".");
  btn(box,"Review controller",()=>send("review")).disabled=!state.pin;
  if(t.isolated){note(box,"Mode scheduling preserves native rules. Return to Native Timer before flag trials.");return;}
  if(!state.ready||!t.current){note(box,"Review again for a complete readback before continuing.");return;}
  const live=t.current;
  const clock=v=>v?String(v.hours).padStart(2,"0")+":"+String(v.minutes).padStart(2,"0"):"unknown";
  const description=r=>(r.enable?"Enabled":"Disabled")+" · "+(state.native.find(p=>p.id===r.effectId)?.name||"Preset")+" (#"+r.effectId+") · "+clock(r.startTime)+"–"+clock(r.endTime)+" · repetition "+r.repetition;
  const blocked=state.pending||state.authority||t.pending||!state.verified||!state.piScheduler;
  note(box,"2 · Save a verified private backup before changing modes. Keep a protected copy away from this Pi.");
  if(!t.managed&&!t.changed.length&&state.piScheduler){
    btn(box,t.checksum?"Create new baseline":"Back up native timers",()=>{
      if(!t.checksum||confirm("Keep the old archive and start a fresh baseline? Slot proofs reset."))return send("timerBackup",{confirm:true});
    }).disabled=blocked;
  }
  if(t.checksum){
    const info=el(box,"details");
    el(info,"summary","Original "+modes[t.original.switchState]+" · "+new Date(t.captured).toLocaleString());
    note(info,t.backup+" · Schedule SHA-256 "+t.checksum);
    note(info,"Compare this checksum with the Pi console before supervised validation. Never share private backup files.");
  }
  note(box,"Calendar entries: "+live.calendar.length+(t.original?" · originally "+t.original.calendar.length:""));
  for(const [label,rows] of [["Now",live.calendar],["Original",t.original?.calendar||[]]]){
    for(const r of rows)note(box,label+" · calendar #"+r.id+" · preset #"+r.effectId+" · "+JSON.stringify(r.startDate)+" "+clock(r.startTime)+" – "+JSON.stringify(r.endDate)+" "+clock(r.endTime));
  }
  if(live.calendar.length||t.original?.calendar.length)note(box,"Stop. Calendar schedules cannot be safely disabled.");
  if(t.drift)note(box,"Presets or controller settings changed since backup. Check independently.");
  note(box,"3 · Native writes "+(t.window?"in supervised "+t.window+" window":"locked")+". Use the local owner procedure in PI.md. Stop if independent recovery is unavailable. Select Manual or Off separately on Home.");
  if(t.pending){
    note(box,"Recovery required. Do not resend. Compare both slots and confirm persistence independently.");
    btn(box,"Reconcile native result",()=>{
      const confirm=prompt("After checking independently, type CHECKED INDEPENDENTLY");
      if(confirm==="CHECKED INDEPENDENTLY")return send("nativeResolve",{confirm});
    });
  }
  for(const r of live.daily){
    const line=panel(box,"Daily slot "+r.id);
    note(line,"Now · "+description(r));
    const old=t.original?.daily.find(x=>x.id===r.id);
    if(old)note(line,"Original · "+description(old));
    if(t.proof.includes(r.id))note(line,"Round-trip readback matched. Physical acceptance is separate.");
    const restore=t.changed.includes(r.id);
    if(!old||!t.window||blocked||t.drift||live.calendar.length||state.playback.mode===2)continue;
    if(!restore&&(t.managed||(t.window==="test"?t.changed.length:!r.enable||!t.proof.includes(r.id))))continue;
    btn(line,restore?"Review restoration":r.enable?"Review disable":"Review enable",async()=>{
      const proposal=await request({op:"nativePreview",slot:r.id});
      const confirm=prompt("Physical schedule change · "+proposal.phrase+"\nOnly enable changes. The request resends the whole slot.\n"+JSON.stringify(proposal.body,null,2)+"\nType "+proposal.phrase+" to authorize once.");
      if(confirm===proposal.phrase)return send("nativeApply",{slot:r.id,token:proposal.token,confirm});
    });
  }
  if(!state.piScheduler)return;
  note(box,"4 · Verify the trial and restore each original flag. Only after physical acceptance, disable verified slots and approve future Pi events. No immediate playback.");
  if(!state.authority)btn(box,"Approve Pi scheduling",()=>{
    const handoff=prompt("Authorize unattended physical lighting, including switching from Off and after reboot. Confirm independent recovery and stop other writers. Type PI OWNS LIGHTS.");
    if(handoff==="PI OWNS LIGHTS")return send("approve",{confirm:true,handoff});
  }).disabled=blocked||!total||t.window!=="accepted"||!t.checksum||t.drift||live.daily.some(r=>r.enable)||live.calendar.length>0||state.playback.mode===2;
  if(t.managed||t.changed.length){
    note(box,"Return ownership · Pause Pi automation first. Restore each changed slot separately, review, then choose Return to Native Timer on Home and verify here.");
    if(t.managed&&!t.changed.length&&!blocked&&state.playback.mode===2)
      btn(box,"Verify native ownership",()=>send("nativeFinish",{confirm:true}));
  }
}

function schedules(){
  const root=el(main,"div","","schedules");
  const rules=state.plan.rules;
  const total=rules.filter(r=>r.enabled).length;
  const card=panel(root,"App automation");
  const heading=row(card);
  el(heading,"span",state.scheduler?.health??(state.ownership==="Recovery Required"?"Recovery Required":state.authority?"Running":"Paused"),(state.scheduler?state.scheduler.health==="Active":state.authority)?"schedule-badge active":"schedule-badge");
  el(heading,"span",total+" of "+rules.length+(rules.length===1?" schedule enabled":" schedules enabled"));
  scheduleSummary(card);
  primaryControls(card,total);
  const maintenance=state.automatic&&state.admin?el(card,"details"):null;
  if(maintenance)el(maintenance,"summary","Maintenance");
  const actions=row(maintenance||card);
  if(state.admin){
    if(state.authority){
      btn(actions,state.mode==="practice"?"Pause automation":"Pause Application Scheduling",()=>{
        if(confirm("Pause all app schedules? Automatic Off will also stop. Current lights will remain unchanged."))return send("pause");
      });
      note(card,"Pausing cancels future actions including Off.");
    }else if(state.mode==="practice"){
      const resume=btn(actions,"Resume automation",()=>{
        if(confirm("Give the practice app ownership of scheduled lighting, including after restart? Only future events will run. This does not change the physical controller."))
          return send("approve",{confirm:true});
      },"accent");
      resume.disabled=!total||!!state.pending||!!state.conflict;
      if(!total)note(card,"Enable a schedule before resuming automation.");
      if(state.pending||state.conflict)note(card,"Review controller state and resolve conflicts before resuming.");
    }else if(!state.piScheduler)note(card,"Physical automation is locked here.");
  }
  btn(actions,"Refresh",()=>send("state"));
  if(state.admin&&state.timers)nativeWizard(root,total);
  if(state.admin&&state.history){
    const log=el(card,"details");
    el(log,"summary","Activity history");
    for(const [time,message] of state.history.slice(0,50))note(log,new Date(time).toLocaleString()+" · "+message);
  }
  if(state.admin&&(!state.authority||state.automatic)){
    const place=el(card,"details");
    el(place,"summary","Household location · "+(state.plan.location?"configured":"set up sunrise and sunset"));
    note(place,"Enter decimal degrees once. Use negative longitude west of Greenwich. Times are estimated on this device in "+state.plan.zone+". Saving updates all solar windows and can change active lighting immediately.");
    const coords=row(place);
    const lat=field(coords,"Household latitude",state.plan.location?.latitude??"","number");
    const lon=field(coords,"Household longitude",state.plan.location?.longitude??"","number");
    lat.step=lon.step="any";
    btn(place,"Save household location",()=>{
      if(!lat.value||!lon.value)throw Error("Enter both coordinates.");
      return send("plan",{plan:{...state.plan,location:{latitude:+lat.value,longitude:+lon.value}}});
    });
  }
  scheduleCalendar(root);
  const bar=row(root);
  el(bar,"h2","Schedules");
  const editor=el(root,"div","","schedule-editor");
  const days=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
  const planFor=updated=>({...state.plan,rules:updated});
  if(state.admin&&(!state.authority||state.automatic)){
    if(rules.length<32)btn(bar,"Add window",()=>edit(-1,{}),"accent");
    else note(root,"All 32 schedule slots are used.");
  }
  if(!rules.length)note(root,state.admin?"Add a window to set the start and end of a lighting routine.":"An administrator can add a lighting routine.");
  for(const [index,rule] of rules.entries()){
    const name=rule.name||title(rule.identity);
    const card=panel(root,name);
    const repeat=rule.days.length===7?"Every day":rule.days.slice().sort().map(i=>days[i]).join(", ");
    const overnight=!rule.startSolar&&!rule.endSolar&&rule.end<rule.start;
    el(card,"b",scheduleBoundary(rule,"start")+" – "+scheduleBoundary(rule,"end")+(overnight?" next day":""));
    note(card,repeat+" · "+title(rule.identity)+(rule.brightness!=null?" · "+Math.round(rule.brightness/255*100)+"%":""));
    if(rule.first||rule.last){
      const fmt=date=>date?new Date(date+"T12:00Z").toLocaleDateString("en-US",{month:"short",day:"numeric",year:rule.annual?undefined:"numeric",timeZone:"UTC"}):"";
      note(card,(rule.annual?"Every year · ":"")+(fmt(rule.first)||"Any start")+" – "+(fmt(rule.last)||"No end date"));
    }
    const controls=row(card);
    el(controls,"span",rule.enabled?"Enabled":"Disabled",rule.enabled?"schedule-badge active":"schedule-badge");
    el(controls,"span","Priority "+(rule.priority||0));
    const action=rule.enabled?"Disable":"Enable";
    if(state.admin||state.mode==="practice"||state.piScheduler&&state.liveAccess&&state.scheduleAccess)btn(controls,action,()=>{
      if(confirm(action+" “"+name+"”? "+(state.authority?"Changes to active lighting take effect immediately.":"Automation stays paused.")))
        return send("toggle",{index,enabled:!rule.enabled});
    });
    if(state.admin&&(!state.authority||state.automatic)){
      btn(controls,"Edit",()=>edit(index,rule));
      btn(controls,"Delete",()=>{
        if(confirm("Delete “"+name+"”? This leaves the preset unchanged."))return send("plan",{plan:planFor(rules.filter((_,i)=>i!==index))});
      },"danger");
    }
  }
  note(root,"Higher priority wins when windows overlap. When the winner ends, an underlying window resumes or the lights turn off.");

  function edit(index,rule){
    editor.replaceChildren();
    const p=panel(editor,index<0?"Add a schedule":"Edit schedule");
    const name=field(p,"Schedule name",rule.name||"");
    name.maxLength=64;
    const choices=identities().filter(([,id])=>!state.private?.[id]&&(state.mode==="practice"||!previewOnly(id))).map(([n,id])=>[id,n]);
    for(const entry of state.native)if(entry.playable&&entry.scheduleID)choices.push([entry.scheduleID,"Controller · "+entry.name]);
    choices.push(["off","Turn lights off"]);
    const preset=select(p,"Action",choices,rule.identity);
    if(!preset.value){el(preset,"option","Choose a replacement for unavailable preset").value="";preset.value="";}
    preset.setAttribute("aria-label","Action");
    const preview=el(p,"div","","schedule-preview");
    function selected(){
      preview.replaceChildren();
      const local=identities().find(([,id])=>id===preset.value);
      if(local)thumbnail(preview,local[0]);
      if(rule.brightness!=null&&preset.value===rule.identity)note(preview,"Saved brightness override · "+Math.round(rule.brightness/255*100)+"%");
    }
    preset.onchange=selected;
    selected();
    note(p,"Choose a shared preset or Off. Personal presets stay private.");
    const clocks=el(p,"div","","schedule-pair");
    function clock(key,label,initial){
      const wrap=el(clocks,"div");
      const kind=select(wrap,label,[["","Fixed Time"],["sunrise","Sunrise"],["sunset","Sunset"]],rule[key+"Solar"]||"");
      kind.setAttribute("aria-label",label);
      const fields=el(wrap,"div","","schedule-clock");
      const [hh,mm]=(rule[key]||initial).split(":").map(Number);
      const hours=select(fields,"Hour",Array.from({length:12},(_,i)=>[i+1,i+1]),hh%12||12);
      const minutes=select(fields,"Minute",Array.from({length:60},(_,i)=>[i,String(i).padStart(2,"0")]),mm);
      const half=select(fields,"AM/PM",[["AM","AM"],["PM","PM"]],hh<12?"AM":"PM");
      for(const [control,title] of [[hours,"hour"],[minutes,"minute"],[half,"AM/PM"]])control.setAttribute("aria-label",label+" "+title);
      const solar=el(wrap,"div");
      const saved=rule[key+"Offset"]||0;
      const direction=select(solar,label+" timing",[["0","At event"],["-1","Before"],["1","After"]],Math.sign(saved));
      const offset=field(solar,label+" offset in minutes",Math.abs(saved)||15,"number");
      offset.min="1";offset.max="180";offset.required=true;
      direction.onchange=update;
      function get(){
        const time=String(+hours.value%12+(half.value==="PM"?12:0)).padStart(2,"0")+":"+minutes.value.padStart(2,"0");
        if(kind.value&&+direction.value&&!offset.validity.valid)throw Error("Choose 1 to 180 whole minutes.");
        return kind.value?{[key]:time,[key+"Solar"]:kind.value,[key+"Offset"]:+direction.value*(+offset.value||0)}:{[key]:time};
      }
      function update(){
        fields.hidden=!!kind.value;
        solar.hidden=!kind.value;
        offset.parentElement.hidden=!+direction.value;
      }
      update();
      return {kind,get,update};
    }
    const start=clock("start","Start","17:00"), end=clock("end","End","23:00");
    const location=el(p,"div");
    note(location,"Solar times are local estimates. Enter the household location for all solar schedules (latitude within 60° of the equator). Choose At event or up to 180 minutes before or after. Each solar schedule needs its own priority.");
    if(state.plan.location)location.firstChild.textContent="Using household location · "+state.plan.zone+". Each solar window needs a distinct priority. End times before the start run into the next day.";
    const coords=row(location);
    const lat=field(coords,"Latitude",state.plan.location?.latitude??"","number");
    const lon=field(coords,"Longitude",state.plan.location?.longitude??"","number");
    lat.step=lon.step="any";
    function visibility(){
      start.update();end.update();
      location.hidden=!start.kind.value&&!end.kind.value;
      coords.hidden=!!state.plan.location;
    }
    start.kind.onchange=end.kind.onchange=visibility;
    visibility();
    el(p,"h3","Repeat");
    const shortcuts=row(p), chips=el(p,"div","","chips");
    const checked=days.map((d,i)=>field(chips,d,!rule.days||rule.days.includes(i),"checkbox"));
    for(const [text,test] of [["Every Day",()=>true],["Weekdays",i=>i<5],["Weekends",i=>i>=5]]){
      btn(shortcuts,text,()=>{checked.forEach((item,i)=>item.checked=test(i));validate();});
    }
    const range=select(p,"Season",[["always","Year-round"],["dates","Specific dates"],["annual","Repeat every year"]],rule.annual?"annual":rule.first||rule.last?"dates":"always");
    range.setAttribute("aria-label","Season");
    const limits=row(p);
    const first=field(limits,"First date",rule.first||"","date"),last=field(limits,"Last date",rule.last||"","date");
    const hint=note(p,"For annual schedules only the month and day matter. December through January is supported.");
    function showDates(){
      limits.hidden=range.value==="always";
      hint.hidden=range.value!=="annual";
    }
    showDates();range.onchange=showDates;
    const ranking=row(p);
    const priority=field(ranking,"Priority (0–99)",rule.priority??0,"number");
    priority.min=0;priority.max=99;
    const enabled=field(ranking,"Enabled",rule.enabled??true,"checkbox");
    note(p,"Try 0 for a normal schedule, 10 for a season, or 20 for a special event. A higher number takes precedence. Equal priorities must not overlap.");
    const feedback=el(p,"p");feedback.setAttribute("role","status");
    const buttons=row(p);
    const save=btn(buttons,"Save window",async()=>{
      const plan=await validate(true);
      if(plan){
        const automatic=state.production&&!state.authority&&!state.scheduleFault&&!window.location.hostname.endsWith(".ts.net")&&plan.rules.some(r=>r.enabled);
        if(automatic&&!confirm("Save and start all enabled schedules? Remove temporary tests first. An active window will change lighting immediately."))return;
        return send("plan",{plan,automatic});
      }
    },"accent");
    btn(buttons,"Cancel",()=>{editor.replaceChildren();error("");bar.querySelector("button")?.focus();});
    function candidate(){
      const one={...rule,identity:preset.value,name:name.value.trim(),enabled:enabled.checked,priority:+priority.value,
        days:checked.flatMap((item,i)=>item.checked?[i]:[]),annual:range.value==="annual",
        first:range.value==="always"?"":first.value,last:range.value==="always"?"":last.value};
      for(const k of ["startSolar","endSolar","startOffset","endOffset"])delete one[k];
      Object.assign(one,start.get(),end.get());
      if(!one.name)delete one.name;
      if(one.identity!==rule.identity)delete one.brightness;
      if(!one.identity)throw Error("Select an available preset or Off.");
      if(!one.days.length)throw Error("Select at least one day.");
      if(!priority.value||!priority.validity.valid)throw Error("Choose a priority from 0 to 99.");
      if(range.value!=="always"&&!one.first&&!one.last)throw Error("Set dates for this season.");
      const updated=rules.slice();
      updated[index<0?updated.length:index]=one;
      const plan=planFor(updated);
      if(!location.hidden){
        if(!lat.value||!lon.value)throw Error("Enter household latitude and longitude for solar times.");
        plan.location={latitude:+lat.value,longitude:+lon.value};
      }
      return plan;
    }
    let check=0,debounce;
    async function validate(submit=false){
      clearTimeout(debounce);
      const token=++check;
      try {
        const plan=candidate();
        const result=await request({op:"validatePlan",plan});
        if(token!==check||!p.isConnected)return;
        if(!result.valid)throw Error(result.error||"Review the schedule times and priorities.");
        feedback.textContent="No conflicting windows.";
        feedback.className="";
        save.disabled=false;
        return plan;
      }catch(err){
        if(token===check){
          feedback.textContent=err.message;
          feedback.className="schedule-error";
          save.disabled=true;
          if(submit)feedback.scrollIntoView({block:"nearest"});
        }
      }
    }
    function changed(){
      check++;
      save.disabled=false;
      feedback.textContent="Checking schedule…";
      clearTimeout(debounce);
      debounce=setTimeout(()=>{if(p.isConnected)validate();},250);
    }
    p.oninput=changed;
    changed();
    editor.scrollIntoView({block:"start"});
    name.focus({preventScroll:true});
  }
}
