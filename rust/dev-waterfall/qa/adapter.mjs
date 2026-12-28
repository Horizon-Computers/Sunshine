// QA only. No extension import, manifest/CSP change, fetch or global switch.
// Keep the original JS projection (including Number coercion, filtering and
// getters/order) exactly. Rust receives only finite timing pairs; names and
// types never cross the boundary. If the bounded kernel is unavailable, the
// exact original *remainder* runs on the same projection without rereading
// potentially stateful input fields.
import {buildWaterfall as original} from "./lib.mjs";
const MAX_RECORDS=1000,MAX_TIMING=1e12;
function project(entries) {
  return (entries || [])
    .filter((e) => (Number(e.duration) || 0) > 0)
    .map((e) => ({
      name: e.name || "", type: e.initiatorType || "other",
      start: Number(e.start) || 0, duration: Number(e.duration) || 0,
    }));
}
function originalRemainder(valid,n) {
  if (!valid.length) return { rows: [], total: 0 };
  const top = [...valid]
    .sort((a, b) => b.duration - a.duration).slice(0, n)
    .sort((a, b) => a.start - b.start);
  const minStart = Math.min(...top.map((e) => e.start));
  const maxEnd = Math.max(...top.map((e) => e.start + e.duration));
  const total = Math.max(1, maxEnd - minStart);
  const rows = top.map((e) => ({
    name: e.name, type: e.type, duration: e.duration,
    offsetPct: ((e.start - minStart) / total) * 100,
    widthPct: Math.max(1, (e.duration / total) * 100),
  }));
  return { rows, total };
}
export async function createWaterfallQa(wasmBytes,enabled=false) {
  const counts={wasm:0, fallback:0, empty:0, records:0};
  const off=(entries,n=12)=>{counts.fallback++;return original(entries,n)};
  if(!enabled)return {buildWaterfall:off,counts};
  let api;
  try {
    const module=await WebAssembly.compile(wasmBytes);
    if(WebAssembly.Module.imports(module).length)throw Error("unexpected WASM import");
    api=(await WebAssembly.instantiate(module,{})).exports;
    if(!(api.memory instanceof WebAssembly.Memory)||
       typeof api.sunshine_waterfall_input_offset!=="function"||
       typeof api.sunshine_waterfall_output_offset!=="function"||
       typeof api.sunshine_waterfall_meta_offset!=="function"||
       typeof api.sunshine_waterfall_build!=="function")throw Error("bad ABI");
  }catch{return {buildWaterfall:off,counts}}
  function buildWaterfall(entries,n=12) {
    // Collected records are ordinary arrays. Preserve unusual array species,
    // overrides or non-array objects by calling the exact original once.
    if(entries && (!Array.isArray(entries) ||
       Object.getPrototypeOf(entries)!==Array.prototype ||
       Object.hasOwn(entries,"filter") || Object.hasOwn(entries,"constructor")))
      return off(entries,n);
    const valid=project(entries);
    if(!valid.length){counts.empty++;return originalRemainder(valid,n)}
    const count=valid.length;
    const fallback=()=>{counts.fallback++;return originalRemainder(valid,n)};
    if(!Array.isArray(valid)||count>MAX_RECORDS||!Number.isSafeInteger(n)||n<0||n>MAX_RECORDS)return fallback();
    try {
      const input=new Float64Array(api.memory.buffer,api.sunshine_waterfall_input_offset(),count*2);
      for(let i=0;i<count;i++) {
        const {start,duration}=valid[i];
        if(!Number.isFinite(start)||Math.abs(start)>MAX_TIMING||!Number.isFinite(duration)||duration<=0||duration>MAX_TIMING)return fallback();
        input[i*2]=start;input[i*2+1]=duration;
      }
      const k=Math.min(n,count);
      if(api.sunshine_waterfall_build(count,n)!==k+1)throw Error("WASM refused bounded call");
      const total=new Float64Array(api.memory.buffer,api.sunshine_waterfall_meta_offset(),1)[0];
      if(!Number.isFinite(total)||total<1)throw Error("bad duration");
      const output=new Float64Array(api.memory.buffer,api.sunshine_waterfall_output_offset(),k*3);
      const rows=[];
      const seen=new Set();
      for(let i=0;i<k;i++) {
        const index=output[i*3],offsetPct=output[i*3+1],widthPct=output[i*3+2];
        if(!Number.isSafeInteger(index)||index<0||index>=count||seen.has(index)||
           !Number.isFinite(offsetPct)||offsetPct<0||!Number.isFinite(widthPct)||widthPct<1)throw Error("bad layout");
        seen.add(index);
        const row=valid[index];
        rows.push({name:row.name,type:row.type,duration:row.duration,offsetPct,widthPct});
      }
      counts.wasm++;counts.records+=count;
      return {rows,total};
    }catch{return fallback()}
    finally {
      try {
        new Float64Array(api.memory.buffer,api.sunshine_waterfall_input_offset(),count*2).fill(0);
        new Float64Array(api.memory.buffer,api.sunshine_waterfall_output_offset(),Math.min(n,count)*3).fill(0);
        new Float64Array(api.memory.buffer,api.sunshine_waterfall_meta_offset(),1).fill(0);
      }catch{}
    }
  }
  return {buildWaterfall,counts};
}
