// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this file,
// You can obtain one at https://mozilla.org/MPL/2.0/.
// QA adapter only. No manifest/CSP change, no network/loader, not imported by the released extension.
import { wordCount } from '../../../extensions/sunshine-reader/lib.js';
export const MAX_UNITS = 1_048_576;

// Supply an already instantiated, trusted, locally built WASM module. A missing
// module, load/ABI failure or larger input always follows the original JS path.
export function createWordCounter(instance) {
  const api = instance?.exports;
  if (!(api?.memory instanceof WebAssembly.Memory) ||
      typeof api.reader_reserve !== 'function' || typeof api.reader_count !== 'function' ||
      typeof api.reader_clear !== 'function') return wordCount;
  return function count(text) {
    if (typeof text !== 'string' || text.length === 0 || text.length > MAX_UNITS) return wordCount(text);
    try {
      const p = api.reader_reserve(text.length) >>> 0;
      if (!p || (p & 1) || p + text.length * 2 > api.memory.buffer.byteLength) return wordCount(text);
      // WebAssembly uses little endian. DataView makes that explicit even on unusual hosts.
      const view = new DataView(api.memory.buffer, p, text.length * 2);
      for (let i = 0; i < text.length; i++) view.setUint16(i * 2, text.charCodeAt(i), true);
      const n = api.reader_count(text.length) >>> 0;
      if (n <= text.length) return n;
    } catch { /* fail closed to the equivalent, existing JS implementation */ }
    finally { try { api.reader_clear(); } catch { /* no further input to broken instance */ } }
    return wordCount(text);
  };
}
