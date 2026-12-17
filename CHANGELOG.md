# Changelog

## v2.1.0 - PC Suite 7.2.1 (partial)

7.2.1 is a full rebuild: every webpack chunk was renumbered, the translation
tables moved from `locales-*.js` into the window bundles, and a fourth window
bundle appeared. The pipeline no longer depends on chunk numbers or minified
variable names.

- Translation table: 227 entries missing from vivo's English table were added
  (17 of them new in 7.2.1: biometric note locking, Markdown export), written
  into all four window bundles (`inject_tables.py`).
- Language switch rewritten as variable-independent patterns (`build_asar.py`).
- Word-level pass: the translate / leave-alone decisions are carried over
  through a content-based chunk map (`tools/chunk_map.py`,
  `tools/retarget_data.py`); embedded JSON blocks are protected from it.
- Sentence-level patches: 1,127 applied as they were, 247 applied in their new
  chunk, 290 rewritten for the new build (`tools/retarget_patches.py`),
  **83 no longer match**.
- vivo's server-pushed Chinese text is filtered again (connection tips), the
  tray menu labels are pinned to English, and BlueLM Copilot uses its local,
  translated welcome and suggestions.
- Phone Mirroring: the locale switch moved to `vivoScreenUI.dll`.
- New `tools/verify_build.py`: syntax of every modified file, embedded JSON
  integrity, language-switch check.

Not done in this release: text introduced in 7.2.1, the 83 unmatched patches,
and the CSS tweaks for longer English labels.

## v2.0.0 - PC Suite 7.0.6 support

Continuation of the upstream 7.0.5 project, adapted to the **7.0.6 CN build**
(installed via `C:\Program Files (x86)\pcsuite`, app dated 2026-10-15).

- Verified upstream patch set against 7.0.6: 1590/1636 exact patches applied
  as-is; 31 strings vivo changed/reverted were re-targeted, 15 author-preference
  date-format patches dropped (vivo rewrote that code).
- 7.0.6 strings translated (~620 new patches): keyboard-collab dialog, calendar
  labels/AM-PM/event blocks, backup/restore dialogs and toasts, Recorder smart
  naming + AI summary errors, album import/sync guide, photo-sync dialogs,
  selection counters, connect-dialog links (USB/QR tips), AI-search error table,
  notes errors, share dialogs, webview debug menu, sync-paused banners.
- **BlueLM Copilot panel** translated end to end: welcome texts, all cold-start
  suggestion chips (~370), deep-thinking toggle, upload/parse states, errors.
- Cloud-config gate patched: the welcome/chips config pushed by vivo's servers
  (Chinese, version-guarded) no longer overrides the local translated config.
- `vivoControl` (Remote PC) pipeline verified on 7.0.6 (20/20 patches).
- Locale injection verified on 7.0.6: 213 keys missing from en_US, 0 uncovered.
- New `scripts/install.ps1`: generic end-user installer (auto-detects install
  folder, backs up to `.old`, installs both asars, flips vivoScreen.exe to
  English, sets config.ini, restarts; `-Restore` rolls everything back).
- New `scripts/gen_missing_keys.py`: regenerates `missing_keys.json` from any
  7.0.6 install so builds are reproducible.
- CSS pipeline made tolerant of files removed in 7.0.6 (137.1d62d6b9.css).

## v1.1.3

- System-tray menu fully English (`Open main window` / `Exit app`) — the
  first line was hardcoded Chinese in the code and ignored every language
  setting until now.
- Sync-settings tab strip (Notes / Calendar / Album / Recorder) no longer
  overflows its pill.

## v1.1.2

- System-tray menu is now always English (`Open main window` / `Exit app`),
  even on machines whose stored settings still say Chinese.
- Second drives/partitions whose `config.ini` still says
  `LanguageID=2052 / LanguageTag=zh_CN` now open a fully English main window.
- Render, child-window and share-preview windows no longer follow the
  OS/browser language; they stay on en_US.
- Tools → Remote PC is English end to end: password-type screens,
  Skip / Previous / Confirm / Next buttons, `No connection history`, and
  the control-mode descriptions.
- Feature settings → Device connectivity → Mirroring shortcuts →
  `Send messages shortcut` shows
  `Quickly send messages in mirrored QQ and WeChat chats.`
- Fixed a bug where the Phone Mirroring window (`vivoScreen.exe`) opened
  in Chinese instead of English: its embedded default locale is now
  `en-US` (the English resources already shipped inside the app).
- Sync settings tab strip (Notes / Calendar / Album / Recorder) no longer
  overflows its pill: the strip was sized for short Chinese labels and
  `Recorder` hung outside.
- New one-click installer for Windows: the release is a `.rar` containing
  `VivoEnglishPatcher.exe` and the translated `app.asar`. The patcher finds
  the Vivo installation itself (Windows records, then standard folders),
  closes Vivo, backs every original up as `.old`, installs the English
  archive, switches Phone Mirroring to English, sets `config.ini` to
  `1033 / en_US`, and restarts Vivo. A Restore button rolls everything back.
  (The two `.py` sources ship in the repository, not in the release.)

## v1.1.0

### Batch 36 — Broken help images, videos and workers fixed
- **Cause (pre-existing vivo bug, not caused by the translation):** the webpack
  `publicPath` (`X.p`) is never assigned in the shipped bundles, so every
  file-referenced asset resolved to `undefinedimgs/...` and failed to load.
  Only base64-inlined images ever displayed. Asset modules are byte-identical
  between the pristine and translated builds, proving the breakage predates
  this project.
- **Fix:** 458 patches rewriting `X.p+"<asset>"` to the relative
  `"<asset>"` (all host pages live in `dist/electron/*.html`, so relative
  paths resolve). Covers `renderer.js`, `child-window.js`,
  `module-share-preview.js` and other bundles: sync/USB/coordination/screen
  guides, tutorial videos (`.mp4`), web workers and icons.
- All 458 target assets verified present in the archive header before
  patching; full pipeline re-ran green (`node --check`, `verify_asar.py`
  with 2 931 en_US keys / 0 missing, `check_newlines.py`).

### Batch 35 — Remote PC window (vivoControl) translated
- **Cause:** Tools → Remote PC opens a window owned by a **second Electron
  app, `vivoControl`** (`vivoControl/resources/app.asar`), which was never
  covered by the translation pipeline.
- **Fix (`patches_vc.json`, 13 patches + `vc_*` pipeline scripts):** flip the
  default locale `vzh_rCN` → `vus` (vivo's own official English locale,
  already shipped inside the app) in `renderer.js`/`main.js`, switch the
  `isEx` flag so components use `$t("remote.*")` instead of hardcoded
  Chinese, and translate the first-run guide (welcome/tour steps).
- New reproducible pipeline mirroring the main one: `vc_unpack.py`
  (extract) → `vc_apply.py` (apply `patches_vc.json`) → `build_vc_asar.py`
  (rebuild + self-verify) → `vc_verify_installed.py` (marker check).

### Batch 35 — V Claw display name
- `小V Claw` → `V Claw` (4 patches): `window.vclawName` in `renderer.js`,
  `child-window.js`, `module-share-preview.js`, plus the V Claw window title
  in `main.js`. Database queries left untouched on purpose.

## v1.1.0
- Released `app.asar` (354 904 405 bytes): everything below, verified by
  two real-machine installs plus the full static pipeline.
- Remote PC window (`vivoControl`) translated end to end via the new
  `patches_vc.json` pipeline (default locale `vzh_rCN` → vivo's own shipped
  English locale `vus`, `isEx` flag, first-run tour).
- `小V Claw` → `V Claw` display name (4 patches, queries untouched).
- Pre-existing vivo asset bug fixed: 458 `X.p` publicPath patches so help
  images, guide videos, workers and icons actually load (they were broken
  in the pristine build too — asset modules are byte-identical).
- AI-assisted translation disclosed in README (standing rules: logs,
  telemetry, SQL logic and native binaries untouched).

## v1.0.0
- Initial release: full English translation of the main `app.asar`
  (1 135 patches), install guide, screenshots, MIT license for the
  project's own scripts and data.
