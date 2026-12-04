# Desktop UI enlargement verification — 2026-12-03

Changed only `static/style.css`, `static/learn.js`, and `static/index.html` in the application. Existing content was retained; no Git operations, schema/auth/backend changes, real inference, or real database writes were performed. Before copies of CSS and learn.js, screenshots, raw Orca results, and test logs are in `benchmarks/desktop-ui/`.

The main shell is centered after the fixed 254px sidebar and capped at 1500px. Theory uses a 1160px cap and the dialog uses 1200px. AI questions are open by default; extra theory and local help remain optional disclosures. The question consent and explicit send behavior are preserved. Dictionary rows remain compact, and quiz remains a distinct menu.

Actual Orca browser measurements at scale 1, with no CSS zoom or browser zoom changes:

| Viewport | Main x / width | Theory x / width | Page height | Horizontal overflow |
| --- | --- | --- | --- | --- |
| 1920 × 1080 | 337 / 1500 | 507 / 1160 | 1080 | No |
| 1650 × 927 | 254 / 1381 | 364.5 / 1160 | 1011 | No |
| 1366 × 768 | 254 / 1097 | 290 / 1025 | 1006 | No |

Scrollbar space accounts for the 15px difference at shorter viewports. At 1920px, theory is centered at x=1087, the center of the viewport after the sidebar. The initial theory card is 679px high; its action row ends at y=925 at the two larger sizes and y=920 at 1366px. A shorter desktop needs vertical scrolling with the AI form open; content was kept readable rather than clipped. Expanded explanations, saved notes, and long answers can require more scrolling.

Computed sizes: page heading 36px (32px at 768px height), concept heading 32px, summary 20px, body note 18px, navigation 17px, stat labels 15px, main buttons 17px / 45px high, question input 18px, quiz options 20px / 66px high. Dialog is 1200px wide at all three desktops and contained within the viewport. Dialog screenshots were visually inspected, including 1366 × 768; expanded material scrolls internally. A 390 × 844 dictionary fallback also has no horizontal overflow.

Validation:

- Offline regression runner: 91 tests passed in 60.645s; outbound sockets blocked, real DB SHA-256/mtime unchanged, model provider uses MockTransport.
- Final relevant regression after all JS changes: 41 tests passed in 22.463s (`verify_ux`, `verify_theory`, `verify_dictionary`, `verify_tutor`).
- `node --check` passed for app.js and learn.js.
- Actual browser fresh fixture: initial/theory, quiz start, full reload/resume, dictionary/modal, two explicit mocked tutor follow-ups, note save, search, daily state and history preservation.
- Actual browser synthetic legacy fixture: initial/theory, complete quiz with detour/resume, dictionary/modal and mocked follow-ups.
- Optional explanation expansion and local help without inference, Escape close and focus restoration passed.
- Screenshots and computed bounding boxes recorded for theory and modal at all three desktop resolutions; quiz screenshot/measurements recorded at 1366px.

The initial sandbox test attempt failed on Windows temporary-directory access; the same offline suite passed outside the sandbox. Test logs containing OpenAI URL strings are from httpx.MockTransport, not real inference.

Live activation: verified 127.0.0.1:8765 listener PID 28716, launched through the project venv PID 13772 with server.py. HTTP health is OK. Served index.html/style.css/learn.js match local bytes exactly, including the versioned asset URLs that avoid stale browser cache. SIWC status is connected, plan scope true, model configured, login pending false; no account identifiers or secrets were recorded. Real DB fingerprint is still unchanged.

Graceful live restart is blocked: original launch parent PID 9228 has exited, the server has no managed Orca terminal and exposes no graceful shutdown endpoint. No force kill or replacement server was attempted. The static UI changes are already served by the running server; any still-needed Python restart requires the owner to supply the original control channel or stop it gracefully. The isolated mock server is stopped after verification.

## Simplification pass — 2026-12-03

Changed `static/learn.js`, `static/style.css`, `static/index.html` (asset version `simple-20261203d`) and the e2e scripts. Concept, purpose, usage, example and caution (plus the easy explanation in the dictionary dialog) are always visible, with no accordion; Today and the dictionary modal share one card. The AI section is "AI에게 물어보기": free text input, one inline consent checkbox, and a send button. The preset topic buttons, local-help disclosure and long instructions are removed. Save appears only after an answer, and the saved-notes block exists only when notes exist. Follow-ups and "아직 모르겠어" / "이해했어 · 다음 이론" are preserved.

Verified in a real browser against a temp DB with mock transport: at 1920×1080 the card is 1160px wide and the page is 1297px tall; at 1366×768 the card is 1025px wide, the page is 1292px tall, and there is no horizontal overflow. The dialog is 1200×707 and inside the viewport. Zero details/summary elements. No request without consent, one request per click, two follow-ups reach 2/8, save adds a note, and deleting it hides the notes block. Offline regression: 91 tests passed, real DB hash unchanged. Live 127.0.0.1:8765 serves index.html, style.css and learn.js byte-identical to disk (static files are read from disk per request), so no restart is needed. Python restart is still blocked as before and was not attempted.
