// Two Matter nodes on simulated transports. Never bind the host's LAN.
import assert from "node:assert/strict";
import {OnOff} from "@matter/main/clusters/on-off";
import {LevelControl} from "@matter/main/clusters/level-control";
import {Invoke} from "@matter/protocol";
import {ServerNode,Environment,ControllerBehavior,NetworkSimulator,Network} from "@matter/main";
import {build,pairing} from "./bridge.mjs";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";

const dir=await mkdtemp(join(tmpdir(),"tlm-"));
const sim=new NetworkSimulator();
const env=Environment.default;
env.set(Network,sim.addHost(1));
const second=new Environment("tester",env);
second.set(Network,sim.addHost(2));
second.vars.set("mdns.networkInterface","fake0");
const calls=[];
const config={epoch:"test",endpoints:{house:{number:2,name:"Exterior House Lights"},
  "preset-a":{number:3,name:"Preset"},"area-b":{number:4,name:"Area"}}};
const create=()=>build(config,async (k,a,v)=>{
  calls.push([k,a,v]);
  return {on:a!=="off",level:v??100};
},dir,"fake0");
const {node,endpoints,sync}=await create();
await node.start();
assert.match(pairing(node).qr,/^[01]{441,}$/);
const peer=await ServerNode.create(ServerNode.RootEndpoint.with(ControllerBehavior),{
  id:"tester",environment:second,commissioning:{enabled:false},network:{port:5551,tcp:false}});
await peer.start();
const client=await peer.peers.commission({pairingCode:pairing(node).code});
assert.ok(node.lifecycle.isCommissioned&&client.lifecycle.isCommissioned);
assert.equal(calls.length,0);
async function send(endpoint,command,cluster=OnOff.Cluster,fields){
  const request=Invoke({endpoint,cluster,command,fields});
  for await(const result of client.interaction.invoke(request))assert.ok(result);
}
await send(2,"on");
await send(2,"moveToLevel",LevelControl.Cluster,{level:127,transitionTime:0,optionsMask:{},optionsOverride:{}});
await send(3,"on");
assert.equal(endpoints.get("preset-a").state.onOff.onOff,false);
await send(4,"off");
await send(2,"off");
assert.deepEqual(calls,[["house","on",undefined],["house","level",128],["preset-a","on",undefined],["area-b","off",undefined],["house","off",undefined]]);
await sync({house:{reachable:true,on:true,level:180},"preset-a":{reachable:true,on:false},"area-b":{reachable:false,on:false}});
assert.equal(endpoints.get("house").state.onOff.onOff,true);
assert.equal(endpoints.get("house").state.levelControl.currentLevel,179);
assert.equal(calls.length,5);
await peer.close();
await node.close();
config.endpoints["preset-a"].name="Updated";
const restored=await create();
assert.equal(restored.node.lifecycle.isCommissioned,true);
assert.equal(restored.endpoints.get("preset-a").number,3);
assert.equal(restored.endpoints.get("preset-a").state.bridgedDeviceBasicInformation.nodeLabel,"Updated");
await restored.node.close();
await rm(dir,{recursive:true});
console.log("Commissioning, CASE commands, state sync and fabric restart passed");
process.exit(0);
