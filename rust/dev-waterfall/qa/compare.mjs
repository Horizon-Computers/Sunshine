import * as original from "./lib.mjs";
import {createWaterfallQa} from "./adapter.mjs";
import {collectResources,renderWith} from "./render.mjs";

const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
let seed=0x4914daef;
const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed};
function equal(a,b) {
 if(Object.is(a,b))return true;
 if(!a||!b||typeof a!=="object"||typeof b!=="object")return false;
 const ak=Object.keys(a),bk=Object.keys(b);
 return ak.length===bk.length&&ak.every((k,i)=>k===bk[i]&&equal(a[k],b[k]));
}
function outcome(fn,entries,n) {
 try{return {value:fn(entries,n)}}
 catch(e){return {error:e.constructor.name+":"+e.message}}
}
function entry(i,start,duration) {
 return {name:"https://synthetic.invalid/asset-"+i+"?test=1", initiatorType:["script","link","img","fetch","other"][i%5],start,duration};
}
function sample(n,ties=false) {
 return Array.from({length:n},(_,i)=>entry(i,ties?(rand()%7):((rand()%1_000_000)/100),ties?(1+rand()%5):((rand()%300_000)/100)));
}
function maliciousLookingButSynthetic() {
 return [{name:"<b>weird & text Ω</b>",initiatorType:"other",start:-0,duration:"2.5"},
   {name:"",initiatorType:"",start:"-0.125",duration:"0.001"},
   {name:true,initiatorType:0,start:null,duration:1},
   {name:"fraction",start:0.125,duration:0.125}, {name:"none",start:undefined,duration:-1}];
}
function stateful() {
 const trace=[];
 let dt=0;
 const e={get duration(){trace.push("duration"+dt);return [2,0][dt++]??2},get start(){trace.push("start");return 100},get name(){trace.push("name");return "x"},get initiatorType(){trace.push("type");return "script"}};
 return {a:[e],trace};
}
const median=v=>[...v].sort((a,b)=>a-b)[v.length>>1];
function measure(a,b,repeat,rounds) {
 let sink=0;
 const consume=v=>v.rows.length+(Number.isFinite(v.total)?v.total:0);
 for(let i=0;i<4;i++){sink+=consume(a());sink+=consume(b())}
 const xx=[],yy=[];
 const one=f=>{const t=performance.now();for(let i=0;i<repeat;i++)sink+=consume(f());return(performance.now()-t)/repeat};
 for(let i=0;i<rounds;i++){
  if(i%2===0){xx.push(one(a));yy.push(one(b))}
  else{yy.push(one(b));xx.push(one(a))}
 }
 return {tsMs:median(xx),rustMs:median(yy),ratio:median(yy)/median(xx),samplesTs:xx,samplesRust:yy,repeat,rounds,sink};
}
export async function run(wasm,{browser=false}={}) {
 const module=await WebAssembly.compile(wasm);
 assert(WebAssembly.Module.imports(module).length===0,"WASM imports");
 const off=await createWaterfallQa(wasm);
 const bad=await createWaterfallQa(new Uint8Array([0]),true);
 const qa=await createWaterfallQa(wasm,true);
 const cases=[
  [[],12],[null,12],[undefined,12],[[],0],[[entry(1,0,1)],0],
  [[entry(1,1,1),entry(2,2,1),entry(3,3,1)],2],
  [sample(1000,true),12],[sample(1000),12],
  [sample(1001),12],[sample(5),-1],[sample(5),1.5],[sample(5),"2"],
  [sample(10),NaN],[sample(10),Infinity],[sample(10),null],[sample(10),undefined],
  [sample(10),1001],[sample(10),1000],
  [[entry(1,0,0),entry(2,0,-1),entry(3,0,NaN)],12],
  [[entry(1,Infinity,1),entry(2,1,Infinity)],12],
  [[entry(1,-Infinity,1)],12],[[entry(1,1e13,1)],12],[[entry(1,1,1e13)],12],
  [[entry(1,-1e12,1e12),entry(2,1e12,1e12)],12],
  [[entry(1,0,Number.MIN_VALUE),entry(2,0,-0),entry(3,-0,Number.MIN_VALUE)],12],
  [maliciousLookingButSynthetic(),12],[[null],12],[{},12],[[entry(1,-1,0.125),entry(2,-0.5,0.125)],2]
 ];
 for(let i=0;i<(browser?110:950);i++){
   const len=rand()%1001, n=[1,5,12,25,100,1000,0,-1,2.2][rand()%9];
   cases.push([sample(len,i%3===0),n]);
 }
 let inputRecords=0,ok=0,errors=0;
 for(const [entries,n] of cases){
  inputRecords+=entries?.length??0;
  const a=outcome(original.buildWaterfall,entries,n),b=outcome(qa.buildWaterfall,entries,n);
  assert(equal(a,b),"mismatch "+JSON.stringify({entries:entries?.slice?.(0,3),n,a,b}));
  if(a.error)errors++;else ok++;
 }
 class EntriesSubclass extends Array {}
 const subclass=new EntriesSubclass(entry(1,1,2),entry(2,2,3));
 const overridden=[entry(1,1,2),entry(2,2,3)];
 overridden.filter=function(pred){return Array.prototype.filter.call(this,pred).reverse()};
 const sparse=[];sparse[3]=entry(1,1,0.125);sparse[7]=entry(2,2,1.25);
 for(const entries of [subclass,overridden,sparse]){
   assert(equal(outcome(original.buildWaterfall,entries,12),outcome(qa.buildWaterfall,entries,12)),"nonstandard/sparse array differs");
 }
 const exactStats={...qa.counts};
 for(const [entries,n] of cases.slice(0,29)){
  const a=outcome(original.buildWaterfall,entries,n);
  assert(equal(a,outcome(off.buildWaterfall,entries,n)),"default path differs");
  assert(equal(a,outcome(bad.buildWaterfall,entries,n)),"broken-module fallback differs");
 }
 assert(off.counts.wasm===0&&bad.counts.wasm===0,"unexpected default activation");
 assert(exactStats.wasm>0&&exactStats.fallback>0&&exactStats.empty>0,"all routes required");
 const stateA=stateful(),stateB=stateful();
 assert(equal(original.buildWaterfall(stateA.a),qa.buildWaterfall(stateB.a))&&equal(stateA.trace,stateB.trace),"stateful JS projection changed");
 const bench={};
 for(const n of [100,500,1000]){
  const entries=sample(n);
  bench["resources"+n]=measure(()=>original.buildWaterfall(entries,12),()=>qa.buildWaterfall(entries,12),n===100?100:n===500?50:30,9);
 }
 let dom=null;
 if(browser) {
   performance.setResourceTimingBufferSize(1000);
   await Promise.all(Array.from({length:24},(_,i)=>fetch("./asset.txt?synthetic-resource="+i,{cache:"no-store"}).then(r=>r.text())));
   const actual=collectResources();
   assert(actual.length>=24&&actual.length<=1000,"actual timing projection missing");
   const box=document.querySelector("#waterfall");
   const mode={...original,buildWaterfall:qa.buildWaterfall};
   const actualCases=[[],actual,sample(1000,true),maliciousLookingButSynthetic()];
   for(const entries of actualCases) {
    const a=renderWith(original,entries,box),b=renderWith(mode,entries,box);
    assert(a===b,"actual DOM renderer mismatch");
   }
   dom={actualTimingRecords:actual.length,rendererFixtures:actualCases.length,actualDOMRows:box.querySelectorAll(".wf-row").length};
 }
 return {mode:browser?"Chromium":"Node",cases:cases.length,inputRecords,ok,errors,actualWasmCalls:exactStats.wasm,actualWasmProjectedRecords:exactStats.records,fallbackCalls:exactStats.fallback,emptyCalls:exactStats.empty,
  defaultOffChecks:29,brokenModuleChecks:29,statefulProjection:true,nonstandardArrayChecks:3,wasmImports:0,bench,dom};
}
