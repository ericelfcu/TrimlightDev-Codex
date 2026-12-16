'use strict';
const el=id=>document.getElementById(id);
const notice=text=>{el('notice').textContent=text;};
let busy=false,review=null;
function click(id,fn){
  if(!el(id))return;
  el(id).onclick=async()=>{
    if(busy)return;
    busy=true;
    try{await fn();}
    catch{notice('Could not verify this step. Check your selection, access and app status before trying again.');}
    finally{busy=false;}
  };
}
async function submit(action,data={},file=null){
  const headers={'X-CSRF-Token':document.querySelector('meta[name=csrf]').content,
    'Content-Type':file?'application/octet-stream':'application/json'};
  if(action==='restore')headers['X-Review']=review;
  const res=await fetch(action,{method:'POST',mode:'same-origin',redirect:'error',cache:'no-store',
    headers,body:file||JSON.stringify(data)});
  if(!res.ok)throw Error();
  return action==='backup'?res.blob():res.json();
}
if(el('archive'))el('archive').onchange=()=>{
  review=null;el('summary').textContent='';el('restore').hidden=true;
};
click('inspect',async()=>{
  const file=el('archive').files[0];
  if(!file||file.size>4194304)throw Error();
  const r=await submit('inspect',{},file);
  if(el('archive').files[0]!==file)return;
  review=r.digest;
  el('summary').textContent=r.zones+' zones · '+r.bulbs+' bulbs · '+r.presets+' local presets · '+
    r.schedules+' schedule rules · '+r.unmatched+' unresolved local references';
  el('restore').hidden=false;
  notice('Archive verified. Compare these counts with Windows. All schedules start paused.');
});
click('restore',async()=>{
  if(!review||!confirm('Import this verified household into the empty app?'))return;
  await submit('restore',{},el('archive').files[0]);
  el('restore').hidden=true;
  notice('Household imported. Restart just the Trimlight app, then open it again.');
});
click('backup',async()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(await submit('backup'));a.download='trimlight-home.tlbackup';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
});
click('savepin',async()=>{
  if(el('pin').value!==el('repeat').value)throw Error();
  await submit('pin',{pin:el('pin').value});
  el('pin').value=el('repeat').value='';
  notice('Saved. Restart the Trimlight app to allow the listed Family accounts.');
});
click('enroll',async()=>{
  if(!confirm('Store credentials on this host? This step does not connect to the controller.'))return;
  const data={client_id:el('client').value,client_secret:el('secret').value};
  el('client').value=el('secret').value='';
  await submit('enroll',data);location.reload();
});
click('discover',async()=>{
  const result=await submit('discover');
  el('zones').replaceChildren(...result.zones.map(z=>{
    const li=document.createElement('li');li.textContent=z.Name+' · '+z.Start+'–'+z.End;return li;
  }));
  el('devices').replaceChildren(...result.devices.map((d,i)=>{
    const b=document.createElement('button');b.id='approve'+i;b.textContent='Approve '+d.name;
    return b;
  }));
  result.devices.forEach((d,i)=>click('approve'+i,async()=>{
    if(!confirm('Have you verified '+d.name+', all ranges and that the other host is stopped?'))return;
    await submit('approve',{ticket:d.ticket,confirm:true});
    el('devices').replaceChildren();
    notice('Approval saved. Restart this app for read-only monitoring. Automation stays paused.');
  }));
  notice(result.devices.length?'Review all ranges before approval.':'No online controller available.');
});
