# Reader block boundaries — isolated DOM QA (MPL-2.0)

This patch is **not applied to the extension**. Based on exact Sunshine main
`91fc27cccb5d90cdce85f7fc4ab1350b4bef7823`, it corrects a reproduced DOM
reading-time error: adjacent paragraphs without inter-tag whitespace comprise
300 rendered words, but detached innerText concatenates them into 299.
The candidate counts rendered text after appending the Reader host. No
manifest, CSP, permission, loader or runtime source is changed by retaining
this QA patch.

Reproduce with Python Playwright, Git and an existing local Chromium:

```sh
python rust/reader-core/qa/reader-block-boundaries.py /path/to/Sunshine /path/to/chromium
```

The script verifies the six stock source Git blobs before copying them into
a disposable directory, replays the separate patch there, serves five
synthetic pages on loopback only, and compares original/patched labels plus
Escape closure and restored scrolling. It does not modify the source
checkout. Only extension URL/i18n and closed-shadow observation are mocked.
On the original Chromium Headless Shell 156.0.8078.79 QA run, the adjacent
paragraph case changed 1→2 minutes while four controls stayed identical.
No JS errors or external requests. This is a DOM regression, **not** a true
installed-extension or toolbar click test. The stock extension service worker
was unavailable in headless shell; validate the real packaged extension and
permissions before ever applying the patch to shipping source. Keep all
experimental Rust/QA paths off by default.
