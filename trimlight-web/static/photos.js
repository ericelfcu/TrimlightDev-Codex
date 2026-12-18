// One local collection per trusted browser origin. No network or controller access.
window.houseViews = function({cc,layout,original,editable,flatten}){
  const canvas=cc('canvas'), ctx=canvas.getContext('2d'), picker=cc('views');
  let album={version:1,revision:0,views:[]}, view, image, frame=[], history=[], changed=false, busy=false;
  const clone=structuredClone;
  function check(ok,message='Invalid photo archive.'){if(!ok)throw Error(message);}
  const report=text=>{cc('photo-status').textContent=text;};
  function sync(){
    picker.disabled=busy||!album.views.length;
    cc('modify').disabled=busy||!view;
    cc('image').disabled=busy||!initialized;
    cc('save-photos').disabled=busy||!initialized||!changed;
    cc('delete-photo').disabled=busy||!view;
    cc('rename-photo').disabled=!view||cc('view-name').value.trim()===view.name;
    cc('undo-path').disabled=!history.length;
    cc('clear-path').disabled=!view?.paths.length;
    cc('add-point').disabled=cc('zoom').disabled=cc('numbers').disabled=!image;
    cc('selected-title').textContent=view?'Edit “'+view.name+'”':'Select or create a photograph first';
    cc('attach').hidden=!view||!!image;
    cc('photo-dirty').textContent=changed?'Unsaved photo changes · Click Save views in Zone Manager to keep them.':'';
  }
  cc('view-name').oninput=sync;
  function action(key,fn,event='onclick'){
    cc(key)[event]=async e=>{
      if(busy){report('Photo operation pending. Try again after it finishes.');return;}
      busy=true;sync();
      try{await fn(e);}catch(error){report(error instanceof DOMException?'Image or browser storage unavailable. Export your work and check permissions.':error.message);}
      finally{busy=false;sync();if(e.target.type==='file')e.target.value='';}
    };
  }
  function database(){
    return new Promise((resolve,reject)=>{
      const request=indexedDB.open('trimlight-house',1);
      request.onupgradeneeded=()=>request.result.createObjectStore('album');
      request.onerror=()=>reject(request.error);
      request.onsuccess=()=>resolve(request.result);
    });
  }
  async function transact(next,key=1){
    // Refuse to rotate a damaged current record over the last good backup.
    const prior=next?await transact():null;
    const expected=prior?await digest(prior):null;
    const checksum=next?await digest(next):null;
    const db=await database();
    try{
      const saved=await new Promise((resolve,reject)=>{
        const tx=db.transaction('album',next?'readwrite':'readonly'), store=tx.objectStore('album'), read=store.get(key);
        tx.onabort=()=>reject(Error('Storage changed or full. Export your draft before reloading.'));
        read.onsuccess=()=>{
          if(!next)return;
          if((read.result?.checksum??null)!==expected||(read.result?.payload?.revision??0)!==album.revision){tx.abort();return;}
          if(read.result)store.put(read.result,0);
          store.put({payload:next,checksum},1);
        };
        tx.oncomplete=()=>resolve(read.result);
      });
      if(!next&&saved){
        check(saved.checksum===await digest(saved.payload),'Stored views damaged. Recover from your exported backup.');
        return saved.payload;
      }
    }finally{db.close();}
  }
  const validName=s=>typeof s==='string'&&s.trim()===s&&s.length>0&&s.length<=64&&!/[<>\x00-\x1f]/.test(s);
  function validate(data){
    check(data?.version===1&&Number.isSafeInteger(data.revision)&&data.revision>=0&&Array.isArray(data.views)&&data.views.length<=32);
    const names=new Set();
    for(const v of data.views){
      check(validName(v.name)&&!names.has(v.name.toLowerCase()),'Use unique photo names of up to 64 characters.');
      names.add(v.name.toLowerCase());
      check(v.photo===null||typeof v.photo==='string'&&v.photo.startsWith('data:image/jpeg;base64,/9j/'));
      check(Number.isInteger(v.total)&&v.total>=1&&v.total<=1800&&Array.isArray(v.paths));
      const used=new Set();
      for(const p of v.paths){
        check(Array.isArray(p.bulbs)&&p.bulbs.length&&Array.isArray(p.points)&&p.points.length&&p.points.length<=128);
        let last=0;
        for(const n of p.bulbs){
          check(Number.isInteger(n)&&n>last&&n<=v.total&&!used.has(n));
          used.add(n);last=n;
        }
        for(const pt of p.points)check(Array.isArray(pt)&&pt.length===2&&pt.every(x=>Number.isInteger(x)&&x>=0&&x<=10000));
      }
    }
    check(new Blob([JSON.stringify(data)]).size<=32000000,'Photo collection exceeds 32 MB. Export and reduce image sizes.');
  }
  async function decode(url){
    if(!url)return null;
    const bytes=Uint8Array.from(atob(url.split(',')[1]),c=>c.charCodeAt(0));
    const bitmap=await createImageBitmap(new Blob([bytes],{type:'image/jpeg'}));
    check(Math.max(bitmap.width,bitmap.height)<=2000);
    return bitmap;
  }
  async function show(index){
    const current=album.views[index];
    const next=await decode(current?.photo);
    image?.close();image=next;view=current;history=[];
    picker.replaceChildren(...album.views.map((v,i)=>new Option(v.name+(v.photo?'':' · paths only'),i)));
    picker.selectedIndex=index;
    cc('view-name').value=view?.name||'';
    sync();
    canvas.hidden=!image;
    if(image){canvas.width=image.width;canvas.height=image.height;}
    cc('zoom').value=1;zoom();draw();
  }
  function zoom(){canvas.style.width=Number(cc('zoom').value)*100+'%';}
  cc('zoom').oninput=zoom;
  function mark(){changed=true;report('Unsaved photo changes · Save views or reset.');}
  function remember(){
    check(view,'Choose a photograph first.');
    history.push(clone(view.paths));if(history.length>60)history.shift();mark();
  }
  function total(){return layout().flatMap(flatten).length;}
  function legacy(){return original().filter(g=>g.points.length).map(g=>({bulbs:flatten(g),points:clone(g.points)}));}
  function ready(){check(initialized,'Wait for browser storage.');check(editable(),'Save or reset the logical zone draft first.');}
  // Original points have no photograph identity. Archive them without binding
  // to an image. Keep an immutable bulb list even across zone splits/merges.
  let initialized=false;
  async function archive(){
    const paths=legacy();
    if(!paths.length)return;
    check(initialized&&!busy&&!changed,'Save photo edits and wait for storage before changing original paths.');
    const key=await digest(paths);
    if(album.views.some(v=>v.legacyKey===key))return;
    const detached={name:'Original paths '+key.slice(0,8),total:total(),photo:null,paths,legacyKey:key};
    const next={...album,views:[...album.views,detached],revision:album.revision+1};
    validate(next);await transact(next);album=next;
    picker.add(new Option(detached.name+' · paths only',album.views.length-1));
    report('Previous paths preserved separately. Replace the original paths image only after checking the match.');
  }
  async function initialize(){
    busy=true;
    let stored;
    try{stored=await transact();}
    catch(err){
      report('Could not read saved views. Use Review previous views and export to a fresh private profile. No changes written.');
      throw err;
    }
    finally{busy=false;}
    if(stored){validate(stored);album=stored;}
    if(album.views.length)await show(Math.max(0,album.views.findIndex(v=>v.name===album.selected)));
    initialized=true;
    await archive();
    if(!view&&album.views.length)await show(0);
  }
  async function open(){
    sync();
    try{await initialize();}finally{sync();}
  }
  action('views',()=>show(picker.selectedIndex),'onchange');
  async function choosePhoto(e){
    ready();
    const file=e.target.files[0];
    check(file&&file.size<=12582912&&['image/png','image/jpeg','image/webp'].includes(file.type),'Choose a JPEG, PNG or WebP up to 12 MB.');
    const replacing=e.target===cc('replace-photo');
    if(replacing)check(view&&confirm('Replace '+view.name+' and keep its paths on this image? Verify alignment before saving.'),'Replacement canceled.');
    const name=replacing?view.name:cc('new-name').value.trim();
    check(validName(name)&&(replacing||!album.views.some(v=>v.name.toLowerCase()===name.toLowerCase())),'Enter a new unique view name.');
    const bitmap=await createImageBitmap(file);
    const c=document.createElement('canvas'), scale=Math.min(1,2000/Math.max(bitmap.width,bitmap.height));
    c.width=Math.max(1,Math.round(bitmap.width*scale));c.height=Math.max(1,Math.round(bitmap.height*scale));
    c.getContext('2d').drawImage(bitmap,0,0,c.width,c.height);bitmap.close();
    const photo=c.toDataURL('image/jpeg',.88);

    const updated={name,photo,total:replacing?view.total:total(),paths:replacing?view.paths:[]};
    if(replacing&&view.legacyKey)updated.legacyKey=view.legacyKey;
    const index=replacing?picker.selectedIndex:album.views.length;
    const views=album.views.slice();views[index]=updated;
    validate({...album,views});album.views=views;
    if(!replacing)cc('new-name').value='';
    mark();await show(index);
  }
  action('image',choosePhoto,'onchange');
  action('replace-photo',choosePhoto,'onchange');
  action('rename-photo',()=>{
    check(view,'Select a view first.');
    const name=cc('view-name').value.trim();
    check(name,'Enter a name before renaming this view.');
    check(validName(name)&&!album.views.some(v=>v!==view&&v.name.toLowerCase()===name.toLowerCase()),'Use a unique name.');
    view.name=name;cc('view-name').value=name;picker.selectedOptions[0].text=name+(view.photo?'':' · paths only');mark();
  });
  action('delete-photo',async()=>{
    if(view&&confirm('Remove this photograph? Keep the paths for replacement or remove an empty view.')){
      view.photo=null;
      const i=picker.selectedIndex;
      if(!view.paths.length)album.views.splice(i,1);
      mark();await show(Math.min(i,album.views.length-1));
    }
  });
  action('save-photos',async()=>{
    ready();
    check(!view||cc('view-name').value.trim()===view.name,'Apply Rename view first or restore the current name.');
    if(!confirm('Store these photos and paths in this browser profile? Only use a private, trusted device.'))return;
    const next={...album,revision:album.revision+1,selected:view?.name};
    validate(next);await transact(next);album=next;changed=false;history=[];report('Views saved on this device. Export a separate backup.');
  });
  action('previous-photos',async()=>{
    if(!confirm('Load the previous saved collection as a draft? Export current edits first.'))return;
    const previous=await transact(null,0);check(previous,'No previous collection.');validate(previous);
    album={...previous,revision:album.revision};mark();await show(album.views.length?0:-1);
  });
  action('reset-photos',async()=>{
    if(!confirm('Discard photo edits and reload the saved collection?'))return;
    const saved=await transact()||{version:1,revision:0,views:[]};validate(saved);
    album=saved;await show(album.views.length?0:-1);changed=false;report('Saved views restored.');
  });
  action('undo-path',()=>{if(history.length){view.paths=history.pop();mark();draw();}});
  const selected=()=>flatten(layout()[cc('path').selectedIndex]);
  action('clear-path',()=>{
    ready();check(view,'Choose a view first.');
    const bulbs=new Set(selected());
    const affected=view.paths.filter(p=>p.bulbs.some(n=>bulbs.has(n)));
    if(affected.length&&confirm('Remove entire intersecting paths for '+affected.reduce((n,p)=>n+p.bulbs.length,0)+' bulbs on this view?')){
      remember();view.paths=view.paths.filter(p=>!affected.includes(p));draw();
    }
  });
  action('canvas',e=>{
    const r=canvas.getBoundingClientRect();
    addPoint([Math.round((e.clientX-r.left)*10000/r.width),Math.round((e.clientY-r.top)*10000/r.height)]);
  });
  action('add-point',()=>addPoint(['x','y'].map(k=>Math.round(cc(k).valueAsNumber*100))));
  function addPoint(point){
    check(point.every(n=>Number.isInteger(n)&&n>=0&&n<=10000),'Enter percentages between 0 and 100.');
    ready();check(image&&view.total===total(),'Wiring size changed. Restore the original layout before editing this view.');
    const bulbs=selected(), path=view.paths.find(p=>p.bulbs.some(n=>bulbs.includes(n)));
    check(!path||JSON.stringify(path.bulbs)===JSON.stringify(bulbs),'A previous zone intersects this selection. Clear its path explicitly before redrawing.');
    check(!path||path.points.length<128,'Path has 128 points.');
    remember();
    if(path)path.points.push(point);else view.paths.push({bulbs,points:[point]});
    draw();
  }
  function positions(path,w,h){
    const pts=path.points.map(([x,y])=>[x*w/10000,y*h/10000]), distances=[0];
    for(let i=1;i<pts.length;i++)distances.push(distances[i-1]+Math.hypot(pts[i][0]-pts[i-1][0],pts[i][1]-pts[i-1][1]));
    if(!distances.at(-1))return path.bulbs.length===1?[pts[0]]:[];
    let j=1;
    return path.bulbs.map((_,i)=>{
      const d=i/Math.max(1,path.bulbs.length-1)*distances.at(-1);
      while(j<pts.length-1&&distances[j]<d)j++;
      const t=(d-distances[j-1])/(distances[j]-distances[j-1]||1);
      return pts[j].map((v,k)=>pts[j-1][k]*(1-t)+v*t);
    });
  }
  function draw(){
    if(!view){cc('coverage').textContent='No saved view selected';return;}
    if(!image){cc('coverage').textContent='Paths retained · attach the matching original image below';return;}
    const w=canvas.width,h=canvas.height;
    ctx.drawImage(image,0,0);ctx.fillStyle='#02081588';ctx.fillRect(0,0,w,h);
    if(view.total!==total()){cc('coverage').textContent='Wiring size mismatch · overlay paused';return;}
    let count=0;
    for(const path of view.paths){
      const points=positions(path,w,h);
      count+=points.length;
      if(!points.length)points.push(path.points[0].map((n,i)=>n*(i?h:w)/10000));
      points.forEach(([x,y],i)=>{
        const n=path.bulbs[i],rgb=frame[n-1]||0;
        ctx.fillStyle='#'+rgb.toString(16).padStart(6,'0');
        ctx.beginPath();ctx.arc(x,y,Math.max(2,w/420),0,2*Math.PI);ctx.fill();
        if(cc('numbers').checked){
          ctx.font='bold '+Math.max(10,w/120)+'px sans-serif';ctx.fillStyle='white';
          ctx.fillText(n,Math.min(x,w-26),Math.max(y-5,12));
        }
      });
    }
    cc('coverage').textContent=count+' / '+view.total+' bulbs · '+view.paths.length+' paths';
  }
  cc('numbers').onchange=draw;
  async function digest(payload){
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(payload)));
    return Array.from(new Uint8Array(bytes),n=>n.toString(16).padStart(2,'0')).join('');
  }
  action('export-photos',async()=>{
    validate(album);
    const payload=clone(album),checksum=await digest(payload),a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify({payload,checksum})],{type:'application/json'}));
    a.download='private-house-views.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
  });
  action('import-photos',async e=>{
    ready();
    const file=e.target.files[0];check(file&&file.size<=40000000);
    let data;try{data=JSON.parse(await file.text());}catch{throw Error('Invalid JSON backup.');}
    check(data&&typeof data==='object');
    const {payload,checksum}=data;
    validate(payload);check(checksum===await digest(payload),'Photo backup checksum failed.');
    for(const v of payload.views){const b=await decode(v.photo);b?.close();}
    if(!confirm('Load this verified backup as a draft? Save views to replace the current collection.'))return;
    album={...payload,revision:album.revision};mark();await show(album.views.length?0:-1);
  },'onchange');
  window.addEventListener('beforeunload',e=>{if(changed){e.preventDefault();e.returnValue=true;}});
  document.addEventListener('cc-frame',e=>{frame=e.detail;if(!cc('photo').hidden)draw();});
  return {open,draw,archive};
};
