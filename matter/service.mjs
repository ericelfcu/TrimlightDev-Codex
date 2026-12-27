import {build,pairing} from "./bridge.mjs";
import {createConnection} from "node:net";
import {setTimeout as wait} from "node:timers/promises";
import {rm,readdir} from "node:fs/promises";

const root="/var/lib/trimlight-matter",iface=process.env.LAN;
if(!/^[a-zA-Z0-9_.-]{1,15}$/.test(iface||""))process.exit(1);
process.umask(0o077);
function call(body){
  return new Promise((resolve,reject)=>{
    const socket=createConnection("/run/trimlight-ipc/control.sock");
    let reply="";
    socket.setTimeout(75000,()=>socket.destroy(Error("timeout")));
    socket.on("connect",()=>socket.write(JSON.stringify(body)+"\n"));
    socket.on("data",chunk=>{reply+=chunk;if(reply.length>32768)socket.destroy(Error("size"));});
    socket.on("error",reject);
    socket.on("end",()=>{try{resolve(JSON.parse(reply));}catch{reject(Error("no confirmation"));}});
  });
}
let epoch, running, snapshot, signature, busy=false, pairingDeadline, last=Date.now();
async function invoke(key,action,value){
  if(busy||!running?.node.lifecycle.isCommissioned||!snapshot?.ticket)throw Error("Busy or unpaired");
  const {ticket,revision}=snapshot;
  busy=true;
  snapshot=null;
  try{
    const reply=await call({op:"command",ticket,revision,key,action,value});
    last=Date.now();
    return reply.state[key];
  }finally{busy=false;}
}
function fabrics(){return Object.keys(running?.node.state.commissioning.fabrics||{}).length;}
async function close(){
  snapshot=null;
  if(running)await running.node.close();
  running=signature=pairingDeadline=undefined;
}
process.on("SIGTERM",()=>{close().finally(()=>process.exit(0));});
setInterval(()=>{
  if(Date.now()-last>100000||pairingDeadline&&Date.now()>=pairingDeadline&&!fabrics())process.exit(1);
},1000);
async function poll(){
  const codes=running?.node.lifecycle.isOnline&&!fabrics()&&pairingDeadline?pairing(running.node):{};
  const cfg=await call({op:"poll",fabrics:fabrics(),epoch,...codes});
  last=Date.now();
  const next=JSON.stringify([cfg.epoch,cfg.endpoints]);
  if(next!==signature)await close();
  epoch=cfg.epoch;
  if(cfg.epoch){
    if(!/^[0-9a-f]{32}$/.test(cfg.epoch))throw Error();
    for(const d of await readdir(root)){
      if(/^[0-9a-f]{32}$/.test(d)&&d!==cfg.epoch)await rm(root+"/"+d,{recursive:true});
    }
  }
  if(!cfg.enabled)return;
  if(!running){
    running=await build(cfg,invoke,root+"/"+cfg.epoch,iface);
    signature=next;
  }
  await running.sync(cfg.state);
  const n=running.node;
  if(!fabrics()&&!cfg.pair){
    if(n.lifecycle.isOnline)await close();
    return;
  }
  if(!fabrics())pairingDeadline=Math.min(pairingDeadline||Infinity,Date.now()+cfg.pair*1000);
  else pairingDeadline=undefined;
  if(!n.lifecycle.isOnline)await n.start();
  snapshot=cfg;
}
while(true){
  if(!busy){
    busy=true;
    try{await poll();}catch{process.exit(1);}finally{busy=false;}
  }
  await wait(3000);
}
