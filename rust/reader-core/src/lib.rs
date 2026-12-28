// This Source Code Form is subject to the terms of the Mozilla Public
// License, v. 2.0. If a copy of the MPL was not distributed with this file,
// You can obtain one at https://mozilla.org/MPL/2.0/.
// Derived from Sunshine Reader's lib.js wordCount (see README for provenance).
#![deny(unsafe_code)]

/// The exact ECMA-262 WhiteSpace and LineTerminator set matched by JS /\s/.
/// Work in UTF-16 code units, including unpaired surrogates, to match JS strings.
#[inline]
pub fn whitespace(c: u16) -> bool {
    matches!(c, 0x0009..=0x000D | 0x0020 | 0x00A0 | 0x1680 | 0x2000..=0x200A
        | 0x2028 | 0x2029 | 0x202F | 0x205F | 0x3000 | 0xFEFF)
}

/// Same result as text.trim().split(/\s+/).filter(Boolean).length for JS strings.
/// No intermediate list, substring allocations, normalization or IO.
pub fn word_count(text: &[u16]) -> u32 {
    let mut count = 0u32;
    let mut in_word = false;
    for &c in text {
        let non_space = !whitespace(c);
        if non_space && !in_word {
            count = count.saturating_add(1);
        }
        in_word = non_space;
    }
    count
}

pub const MAX_UNITS: usize = 1_048_576;

// A single-thread, isolated WASM instance is owned by a trusted extension
// adapter. No caller-supplied pointers, imported functions or host APIs.
// JS writes the owned input buffer after reserve returns, then invokes count.
#[cfg(target_arch = "wasm32")]
mod wasm {
    use super::{word_count, MAX_UNITS};
    use std::cell::RefCell;
    thread_local! { static INPUT: RefCell<Vec<u16>> = const { RefCell::new(Vec::new()) }; }

    #[allow(unsafe_code)]
    #[no_mangle]
    pub extern "C" fn reader_reserve(len: u32) -> u32 {
        INPUT.with(|cell| {
            let mut input = cell.borrow_mut();
            input.fill(0);
            input.clear();
            let len = len as usize;
            if len == 0 || len > MAX_UNITS || input.try_reserve_exact(len).is_err() {
                return 0;
            }
            input.resize(len, 0);
            input.as_mut_ptr() as usize as u32
        })
    }

    #[allow(unsafe_code)]
    #[no_mangle]
    pub extern "C" fn reader_count(len: u32) -> u32 {
        INPUT.with(|cell| {
            let mut input = cell.borrow_mut();
            let result = if (len as usize) == input.len() { word_count(&input) } else { u32::MAX };
            input.fill(0);
            input.clear();
            result
        })
    }

    #[allow(unsafe_code)]
    #[no_mangle]
    pub extern "C" fn reader_clear() {
        INPUT.with(|cell| {
            let mut input = cell.borrow_mut();
            input.fill(0);
            input.clear();
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn count(s: &str) -> u32 { word_count(&s.encode_utf16().collect::<Vec<_>>()) }
    #[test] fn empty_and_mixed() { assert_eq!(count(""),0); assert_eq!(count("  \r\n\t "),0); assert_eq!(count("un  deux\n trois"),3); }
    #[test] fn unicode_spaces() { assert_eq!(count("a\u{FEFF}b\u{202F}c\u{00A0}d\u{2028}e"),5); }
    #[test] fn js_not_rust_whitespace() { assert_eq!(count("a\u{0085}b\u{180e}c\u{200b}d"),1); }
    #[test] fn raw_surrogates_and_nul() { assert_eq!(word_count(&[0xD800,0,0x0020,0xDC00]),2); }
    #[test] fn max_buffer() { let s=vec![0x61;MAX_UNITS]; assert_eq!(word_count(&s),1); }
}
