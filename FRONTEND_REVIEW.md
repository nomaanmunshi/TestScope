# Frontend review

Reviewed on 10 December 2026. Backend behavior and measured snapshot data were retained.

## Issues fixed

- Mobile CSS hid the repository selector, theme switch, and CLI reference. Mobile now uses labelled navigation and retains those controls.
- Supporting text was often 8–10 px. The shared type scale now uses 12–14 px for supporting text and table content, with larger form controls on phones.
- Repeated labels, numbered sections, icon tiles, and a zero-percent ring added noise. Recent results now appear before the coverage previews.
- `TIMEOUT` was missing from the status filter. The run list also stopped at 100 records without a way to continue. It now loads 20 records at a time through an explicit control.
- Search and status filters survived a successful import and could hide the imported results. Successful imports reset them; rejected imports retain the previous state.
- Button roles replaced table-row semantics. Run names now use native buttons inside normal table rows. The inspection dialog has an accessible title.
- Wide tables and long output blocks could not be scrolled with the keyboard. Their containers are now focusable.

- Deployment could mix cached JavaScript with new HTML. Static exports now put a SHA-256 content version on each stylesheet and script URL. Inline offline reports remain self-contained. A regression check verifies that changing JavaScript changes its URL without changing the stylesheet URL.

## Verification

[Recorded output](tests/frontend-verification.json): 33 functional checks passed; no page JavaScript errors. Checks include 320, 390, 768, and 1440 px layouts, both themes, keyboard inspection and scrolling, import rejection, pagination, and offline HTML export.

Axe-core 4.11.0 reported no WCAG A/AA rule violations across six views, two widths (390 and 1440 px), and both themes: 24 screen states. This automated scan does not replace testing with a screen reader or a physical phone.

Run the functional checks with `PYTHONPATH=. python tests/browser_smoke.py` after installing Playwright and its Chromium browser. `TESTSCOPE_BROWSER` optionally selects an existing Chromium executable. `TESTSCOPE_AXE` optionally points to `axe.min.js` and enables the 24 accessibility scans.

Impeccable 4.13.7 was downloaded at commit [`06493d7`](https://github.com/pbakaus/impeccable/commit/06493d77ec5f6cef2d6feca5d7d5f96ed4566f38). Its context and design detector were run against the frontend. The source scan reported only common-font warnings for Geist and Space Grotesk, repeated for source and generated assets. Those fonts were retained to preserve the established reference. No detector rules were suppressed. The tool adds no runtime dependency to TestScope.
