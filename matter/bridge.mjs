// Dedicated service account. No HTTP listener, generic RPC, controller keys or shell access.
import {ServerNode, Environment, Logger} from "@matter/main";
import {AggregatorEndpoint} from "@matter/main/endpoints/aggregator";
import {BridgedDeviceBasicInformationServer as Basic} from "@matter/main/behaviors/bridged-device-basic-information";
import {DimmableLightDevice as Light, DimmableLightRequirements as L} from "@matter/main/devices/dimmable-light";
import {OnOffLightDevice as Area, OnOffLightRequirements as A} from "@matter/main/devices/on-off-light";
import {OnOffPlugInUnitDevice as Switch, OnOffPlugInUnitRequirements as P} from "@matter/main/devices/on-off-plug-in-unit";
import {createHash} from "node:crypto";
import QR from "qrcode";

Logger.log=()=>{};
const hash=s=>createHash("sha256").update(s).digest("hex").slice(0,32);
function unsupported(){ throw Error("Unavailable"); }
export function pairing(node){
  const {manualPairingCode:code,qrPairingCode}=node.state.commissioning.pairingCodes;
  return {code,qr:Array.from(QR.create(qrPairingCode).modules.data).join("")};
}
export async function build(config,invoke,dir,iface){
  const env=Environment.default;
  env.vars.set("storage.path",dir);
  env.vars.set("mdns.networkInterface",iface);
  const node=await ServerNode.create({id:"household",network:{port:5540,tcp:false},
    basicInformation:{vendorName:"Development",vendorId:0xfff1,productId:0x8000,
      productName:"Trimlight V2",serialNumber:hash(config.epoch)},
    productDescription:{deviceType:AggregatorEndpoint.deviceType}});
  const bridge=await node.add(AggregatorEndpoint,{id:"bridge",number:1});
  const endpoints=new Map();
  for(const [key,{number,name}] of Object.entries(config.endpoints)){
    const house=key==="house",momentary=/^(preset|rgb)-/.test(key);
    const [Device,Requirements]=house?[Light,L]:momentary?[Switch,P]:[Area,A];
    function dispatch(context,action,value){
      if(!context.session?.fabric||!context.message)return unsupported();
      return invoke(key,action,value);
    }
    class Power extends Requirements.OnOffServer {
      async on(){
        const result=await dispatch(this.context,"on");
        this.state.onOff=momentary?false:result.on;
      }
      async off(){
        if(!momentary)this.state.onOff=(await dispatch(this.context,"off")).on;
      }
      toggle(){return unsupported();}
      offWithEffect(){return this.off();}
      onWithRecallGlobalScene(){return unsupported();}
      onWithTimedOff(){return unsupported();}
    }
    class Level extends L.LevelControlServer {
      handleOnOffChange(){}
      async moveToLevel({level}){
        if(!Number.isInteger(level)||level<1||level>254)return unsupported();
        const r=await dispatch(this.context,"level",Math.round(level*255/254));
        this.state.currentLevel=Math.max(1,Math.round(r.level*254/255));
      }
      moveToLevelWithOnOff(data){return this.moveToLevel(data);}
      move(){return unsupported();}
      moveWithOnOff(){return unsupported();}
      step(){return unsupported();}
      stepWithOnOff(){return unsupported();}
    }
    let label="";
    for(const c of name){if(Buffer.byteLength(label+c)>32)break;label+=c;}
    const ep=await bridge.add(Device.with(Basic,Power,...(house?[Level]:[])),{
      id:"light"+number,number,bridgedDeviceBasicInformation:{
        reachable:false,uniqueId:hash(config.epoch+":"+key),nodeLabel:label}
    });
    endpoints.set(key,ep);
  }
  async function sync(state){
    for(const [key,ep] of endpoints){
      const {reachable,on,level}=state[key];
      const patch={bridgedDeviceBasicInformation:{reachable},onOff:{onOff:on}};
      if(key==="house")patch.levelControl={currentLevel:level==null?null:Math.max(1,Math.round(level*254/255))};
      await ep.set(patch);
    }
  }
  return {node,endpoints,sync};
}
