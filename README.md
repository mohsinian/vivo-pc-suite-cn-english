# Vivo PC Suite (CN) — English translation

Unofficial English translation of the **Chinese-market version** of vivo PC Suite
(`vivo办公套件`), the build phones with a China ROM are locked to. It has no
language setting, and the global client refuses to connect to CN-ROM phones
("Unable to connect to Office Kit versions for other regions").

| Release | vivo PC Suite version | State |
|---|---|---|
| v2.1.0 | **7.2.1** (Dec 2026 build) | Working, **partial**: main screens, connection dialogs and Copilot are English; some less-used screens still contain Chinese |
| v2.0.0 | 7.0.6 | Complete for that version |

> **Community continuation.** Built on
> [**Lordlorio's Vivo-PC-Suite-PC-Companion-Suite-Chinese-Version-English-Translation**](https://github.com/Lordlorio/Vivo-PC-Suite-PC-Companion-Suite-Chinese-Version-English-Translation)
> (7.0.5, MIT). The pipeline, most translation data and the Remote PC patches come
> from that project. Please star it too.

**Unofficial — not affiliated with or endorsed by vivo.**

## Install (Windows)

1. Download `app.asar`, `app_vc.asar`, `install.ps1` and `SHA256SUMS.txt` from the
   [Releases page](../../releases) into **one folder**.
2. Verify the checksums if you like (`certutil -hashfile app.asar SHA256`).
3. Right-click `install.ps1` → **Run with PowerShell** as administrator, or from an
   admin prompt: `powershell -ExecutionPolicy Bypass -File .\install.ps1`.
4. Click **Yes** on the UAC prompt within two minutes (Windows dismisses it after that).

The installer finds the install folder, closes vivo, backs every original up as
`.old`, installs the translated archives, switches Phone Mirroring to English,
sets `config.ini` to `1033 / en_US` and restarts the app.

**Undo:** `install.ps1 -Restore` as administrator.

## What is translated in 7.2.1

- Every window (main, notes, share preview, camera/notice) uses vivo's own English
  translation table, completed with the 227 entries vivo left untranslated.
- About 2,600 hardcoded labels and messages translated by word, plus about 1,370
  sentence-level patches carried over from the 7.0.x releases.
- Phone Mirroring and Remote PC windows.
- Text that vivo's servers push at runtime (connection tips, tray menu, Copilot
  welcome and suggestions) is replaced by English.

### Known gaps in 7.2.1

- **83 older patches no longer match**, and **text introduced in 7.2.1 has not been
  translated yet**. Less-used screens may show Chinese.
- The layout tweaks that stop longer English labels from overflowing were not
  carried over; a button or tab may look slightly cramped.
- BlueLM Copilot's chat *replies* come from vivo's cloud model and may be Chinese.
  Ask it once to reply in English.
- An official app update overwrites everything; re-apply afterwards.

Please open an issue with a screenshot for anything still in Chinese.

## How it works

PC Suite is an Electron app: nearly all UI lives in `resources/app.asar`. The
pipeline rewrites exact string spans and the English translation table inside the
archive, and flips three language decisions per window. Connection logic, sync,
telemetry and native binaries are untouched, apart from one byte in the Phone
Mirroring binary that selects its built-in English resources.

vivo renumbers every code chunk on each release, so nothing in the pipeline is
tied to file names or minified variable names: patch targets are carried over by
content (see `tools/`).

## Build from source

Needs **Python 3**, **Node.js**, and the untouched `app.asar` files from your own
7.2.1 CN install.

```bat
set PC_ASAR_SRC=C:\path\to\original\app.asar
set PC_ASAR_DST=C:\path\to\output\app.asar

py inject_locales.py        :: completes the English table -> en_US_tables.json
py apply_literals.py --apply
py inject_tables.py         :: writes the completed table into the window bundles
py mk_css_patch.py
py build_asar.py
py tools\verify_build.py . %PC_ASAR_SRC% %PC_ASAR_DST%.new
```

The Remote PC archive is rebuilt with `vc_unpack.py` → `vc_apply.py` →
`build_vc_asar.py` (`VC_ASAR_SRC` / `VC_ASAR_DST`).

When vivo ships a new version:

1. `py tools\chunk_map.py <old_asar> <new_asar> chunk_map.json` — which old chunk became which new one.
2. `py tools\retarget_data.py . <old_asar> <old_map_files.json> <old_skip.json> <new_asar> chunk_map.json out` — carries the word-level translate / leave-alone decisions over.
3. `py apply_literals.py --apply`, then `py tools\retarget_patches.py . <new_asar> chunk_map.json out` — rewrites the patches that no longer matched.

Check `out\manual.txt` from step 3: it lists the text vivo changed, which needs new
translations by hand.

| Script | Role |
|---|---|
| `inject_locales.py` / `inject_tables.py` | Completes the English translation table and writes it into the bundles |
| `apply_literals.py` | Word-level translations + `patches.json` (fails loudly on unexpected counts) |
| `patches.json`, `map_en*.json`, `literals.json`, `map_files.json`, `skip.json` | Translation data for the current version (7.0.6 data is at tag `v2.0.0`) |
| `build_asar.py`, `verify_asar.py`, `check_newlines.py` | Rebuild and integrity checks |
| `tools/` | Carrying the translation over to a new vivo release |
| `scripts/install.ps1` | End-user installer |

## Attribution & license

Original 7.0.5 project, tooling and translation data: **Lordlorio** (MIT); this
repository is a derivative work under the same license. 7.0.6 and 7.2.1
adaptations: this repository's contributors.

## Disclaimer

This repository contains translation data and tooling only. Release assets
include a **modified copy of vivo's proprietary application archives**, provided
so that users who own the software can run it in English; all rights to the
original application remain with vivo. Use at your own risk and keep the `.old`
backups the installer creates.
