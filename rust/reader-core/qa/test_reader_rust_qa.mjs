// MPL-2.0; QA only: no user page, profile, extension permissions or network.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { performance } from 'node:perf_hooks';
import { wordCount } from '../../../extensions/sunshine-reader/lib.js';
import { createWordCounter, MAX_UNITS } from './reader-rust-qa.js';
const file = process.env.SUNSHINE_READER_WASM;
assert.ok(file, 'Build the local WASM module and set SUNSHINE_READER_WASM');
const module = await WebAssembly.compile(readFileSync(file));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const instance = await WebAssembly.instantiate(module, {});
const candidate = createWordCounter(instance);
const x = instance.exports;

test('all 65536 UTF-16 units, including ECMA/Unicode disagreements', () => {
  for (let i=0; i<65536; i++) {
    const s = 'x' + String.fromCharCode(i) + 'y';
    assert.equal(candidate(s), wordCount(s), `U+${i.toString(16)}`);
  }
});
test('mixed strings and seeded differential fuzz', () => {
  let seed=2701;
  const rand=()=>{ seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed; };
  const boundaries=[' ', '\t', '\n', '\uFEFF', '\u202F', '\u0085', '\u180e', '\u200b','a','😃','\ud800','\0'];
  for (let i=0;i<20000;i++) {
    let s=''; const n=rand()%256;
    for(let j=0;j<n;j++) s+=rand()%3===0?String.fromCharCode(rand()&65535):boundaries[rand()%boundaries.length];
    assert.equal(candidate(s),wordCount(s));
  }
});
test('boundary, fallback and input buffer cleanup', () => {
  assert.equal(candidate(''),0);
  for (const n of [1,32,MAX_UNITS,MAX_UNITS+1]) {
    const s='a '.repeat(Math.ceil(n/2)).slice(0,n);
    assert.equal(candidate(s),wordCount(s));
  }
  assert.equal(createWordCounter(null)('a b'),2);
  assert.throws(()=>candidate(123),TypeError); // match original non-string input
  assert.equal(x.reader_reserve(MAX_UNITS+1),0);
  const p=x.reader_reserve(4); const v=new Uint16Array(x.memory.buffer,p,4);
  v.set([97,32,98,99]); assert.equal(x.reader_count(4),2);assert.deepEqual([...v],[0,0,0,0]);
  const p2=x.reader_reserve(4);const v2=new Uint16Array(x.memory.buffer,p2,4);v2.fill(97);
  assert.equal(x.reader_count(3)>>>0,0xffffffff);assert.deepEqual([...v2],[0,0,0,0]);
  assert.equal(x.reader_reserve(0),0);
});
test('microbenchmark includes WASM input copying and cleanup, report only', () => {
  const samples = ['Lorem ipsum — texte en français.\u00A0'.repeat(20), 'Article Horizon avec des mots et des espaces.\n'.repeat(5000)];
  for (const s of samples) {
    const reps=s.length<10000?1000:40;
    const measure=fn=>{let sum=0;let start=performance.now();for(let i=0;i<reps;i++)sum+=fn(s);return [performance.now()-start,sum]};
    measure(wordCount);measure(candidate);
    const js=[],wasm=[];
    for(let i=0;i<7;i++){let a,b;if(i%2===0){a=measure(wordCount);b=measure(candidate)}else{b=measure(candidate);a=measure(wordCount)}assert.equal(a[1],b[1]);js.push(a[0]);wasm.push(b[0]);}
    js.sort((a,b)=>a-b);wasm.sort((a,b)=>a-b);
    console.log(JSON.stringify({units:s.length,reps,js_median_ms:js[3],wasm_median_ms:wasm[3],ratio:wasm[3]/js[3]}));
  }
});
