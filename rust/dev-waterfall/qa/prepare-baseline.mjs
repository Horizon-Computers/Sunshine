import {readFile,mkdir,writeFile,copyFile} from "node:fs/promises";
import {createHash} from "node:crypto";
import {resolve,dirname,join} from "node:path";
import {fileURLToPath} from "node:url";
const qa=dirname(fileURLToPath(import.meta.url));
const root=resolve(process.argv[2]??".");
const out=resolve(process.argv[3]??"./waterfall-qa-run");
const expected={"lib.js":"db5d1ea334945bb6d1254aab09b39dfa3a163af5","dashboard.js":"7c82326b08a3cd200fca749963e3ab416306ec44"};
const source={};
for(const [file,sha] of Object.entries(expected)){
 const b=await readFile(join(root,"extensions/sunshine-dev",file));
 const h=createHash("sha1").update("blob "+b.length+"\0").update(b).digest("hex");
 if(h!==sha)throw Error("Git source hash mismatch "+file);
 source[file]=b.toString("utf8");
}
const lib=source["lib.js"],dashboard=source["dashboard.js"];
const p=lib.indexOf("export function buildWaterfall(");
const end=lib.indexOf("// ---------- Historique",p);
const fn=lib.slice(p,end).trim(),b=fn.indexOf("  const valid = "),split=fn.indexOf("  if (!valid.length)",b);
if(p<0||end<p||b<0||split<b)throw Error("source function changed");
const adapter=await readFile(join(qa,"adapter.mjs"),"utf8");
const projection=fn.slice(b,split).replace("const valid =","return");
const remainder=fn.slice(split);
if(!adapter.includes(projection)||!adapter.includes(remainder))throw Error("JS projection / fallback differs from original");
const collectStart=dashboard.indexOf('  const resourceEntries = performance.getEntriesByType("resource");');
const collectEnd=dashboard.indexOf("  const all = document.getElementsByTagName",collectStart);
const renderStart=dashboard.indexOf("function renderWaterfall(resources) {");
const renderEnd=dashboard.indexOf("function renderHistory()",renderStart);
if(collectStart<0||collectEnd<collectStart||renderStart<0||renderEnd<renderStart)throw Error("dashboard entry changed");
await mkdir(out,{recursive:true});
await writeFile(join(out,"lib.mjs"),lib);
await writeFile(join(out,"render.mjs"),`export function collectResources(){\n${dashboard.slice(collectStart,collectEnd)}\nreturn resources;\n}
export function renderWith(lib,resources,box){
const $=(selector)=>{if(selector!== "#waterfall")throw Error("Unexpected selector");return box;};
const t=(key)=>key;
${dashboard.slice(renderStart,renderEnd)}
renderWaterfall(resources);
return box.innerHTML;
}
`);
for(const f of ["adapter.mjs","compare.mjs","waterfall.wasm"])await copyFile(join(qa,f),join(out,f));
await writeFile(join(out,"asset.txt"),"synthetic waterfall fixture\n");
await writeFile(join(out,"browser.html"),`<!doctype html><meta charset="utf-8"><title>Sunshine Dev Waterfall QA</title><div id="waterfall"></div><script type="module">import {run} from "./compare.mjs";try{window.QA=await run(new Uint8Array(await(await fetch("./waterfall.wasm")).arrayBuffer()),{browser:true});}catch(e){window.QA={error:String(e),stack:e.stack}};</script>`);
console.log("Verified exact public sources, textual identical projection/fallback and exact dashboard collection/render snippets.");
