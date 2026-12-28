# Sunshine Dev — Rust/WASM Waterfall QA

Real port of the existing `buildWaterfall()` sorting/selection and normalized
timeline geometry from `extensions/sunshine-dev/lib.js` on public Sunshine
main `91fc27cccb5d90cdce85f7fc4ab1350b4bef7823`.
Exact lib SHA Git `db5d1ea334945bb6d1254aab09b39dfa3a163af5`, dashboard
`7c82326b08a3cd200fca749963e3ab416306ec44`. The real dashboard collection caps
resources at 1,000 and displays the 12 longest, then sorts by start. Rust
selects that prefix without sorting discarded resources, preserves both
stable orderings and performs the exact bounded f64 arithmetic.

## Scope and guard

**OFF by default**, standalone QA only; no shipping extension imports,
manifest, CSP, permission, URL filtering, navigation or Chromium changes.
The JavaScript projection (filter, Number coercion, name/type defaults and
property read order) remains byte-equivalent to the original and the fallback
remainder is textually identical. Fallback runs on the same projection to
avoid re-reading stateful getters. Nonstandard array methods/species fall
back to the original call. Bounded numeric path: at most 1,000 already valid
records, start and positive duration finite and absolute timing <= 1e12 ms,
integer limit 0–1,000. Everything else uses exact original JavaScript.
Only start and duration enter the module; names, URLs and initiator types
stay JS, output index/geometry only. Fixed buffers bounded and cleared;
no host imports, unsafe blocks or raw pointer reads, only unique scoped WASM
ABI symbol attributes. No network loader or tracker.

The local Chromium QA uses the exact dashboard resource collection snippet
and the exact renderWaterfall DOM function (verified dashboard Git blob).
Twenty-four fetched resources are synthetic loopback-only; observed 29 actual
PerformanceResourceTiming records including page resources. DOM output
matched for four fixtures. This is **not** an installed-extension or toolbar
test and does not imply the module can ship under current CSP. No browser
engine port or global Sunshine speed claim.

## Reproduce

Existing Rust 1.101.0, installed wasm32-unknown-unknown, Node 24, optionally
Python Playwright + existing Chromium. From repository root:

```sh
cargo test --manifest-path rust/dev-waterfall/Cargo.toml --offline --locked --release
rustc --edition=2021 --target wasm32-unknown-unknown --crate-type cdylib \
  -C opt-level=3 -C lto=yes -C codegen-units=1 -C panic=abort -C strip=symbols \
  rust/dev-waterfall/src/lib.rs -o rust/dev-waterfall/qa/waterfall.wasm
node rust/dev-waterfall/qa/prepare-baseline.mjs . waterfall-qa-run
node --input-type=module - <<'NODE'
import {readFile} from "node:fs/promises";
import {run} from "./waterfall-qa-run/compare.mjs";
console.log(JSON.stringify(await run(new Uint8Array(await readFile("./waterfall-qa-run/waterfall.wasm"))),null,2));
NODE
python rust/dev-waterfall/qa/browser_qa.py waterfall-qa-run /path/to/chromium
```

Archive includes exact baseline under baseline/; call prepare-baseline with
baseline/ and desired disposable output. Source patch excludes generated
WASM, separately included with hash. All inputs are synthetic or loopback
timing (not personal browser history or live websites). No external traffic,
production or Chromium compilation.

## Results

6 Rust tests, including maximum capacity, deterministic duration/start ties,
zero limit, negative start/tiny positive duration and malformed protocol.
Node 979 cases /474,079 input entries, 977 successful exact comparisons and 2
matching error outcomes. 758 actual WASM calls /373,665 projected records
(including one separate sparse control), 217 fallback calls, 6 empty results.
Chromium 156.0.8078.79: 139 cases /56,590 input records, 137 successful and
2 exact error outcomes, 93 WASM calls /44,227 projected records, 42 fallback,
6 empty. Default off and malformed module 29 controls each; 3 nonstandard/
sparse controls and stateful getter order exact. Chrome exact DOM renderer
4 fixtures including 29 actual local timing records, no JS error or external
traffic. Both corpora overlap and repeated campaigns are not new distinct
tests. WASM 37,012 bytes SHA256
63279598399c3c4d39051e7421614ade309a91958db6906fc153b518378ff69b.

Final alternating median times per complete buildWaterfall call (ms), including
JavaScript projection, transfer, Rust selection and JS rendering data:

| Resource count | Node original → candidate | Chromium original → candidate |
|---|---:|---:|
| 100 | 0.0762 → 0.0845 | 0.0250 → 0.0220 |
| 500 | 0.3184 → 0.0795 | 0.2120 → 0.0840 |
| 1000 | 0.5361 → 0.1419 | 0.4767 → 0.1800 |

First Chromium campaign 0.032→0.023, 0.194→0.082 and 0.757→0.347 ms.
Node 100 smaller sample was faster initially but slower in final rerun;
large calls faster in both measured campaigns. Shared CPU/GC variability
and actual audit runs once; absolute savings only ~0.3–0.4 ms for 1,000
resources, not an end-to-end UI speedup. Keep QA disabled and avoid
changing shipping permissions for this small component benefit. Validate
actual packaged extension and measured end-user audit responsiveness
before any possible activation.
