# Development Guide

This guide is for contributors working on the BI Tools repository. Coding-agent operating rules, restrictions, and file-map details remain in [`AGENTS.md`](../AGENTS.md).

## 1. Local Setup

Requirements:

- Windows
- Python 3.11+
- `pip install -r requirements.txt`
- Optional: Power BI Desktop for local `.pbix`/XMLA work
- Optional: Playwright Chromium for TSD screenshot capture and browser smoke tests

```powershell
python -m pip install -r requirements.txt
python -m server --no-browser --port 8800
```

The app server only binds `127.0.0.1`. Outputs go to `outputs\`; settings go to `data\settings.json`. Both are runtime folders and must not be committed.

## 2. Tests and Linting

Run the standard checks before opening a PR:

```powershell
python -m unittest discover -s tests -t .
python -m flake8 .
```

`tests\test_architecture.py` enforces structural constraints, including:

- no persistent SQLite databases;
- no sync program, Admin API, Scanner API, or Graph upload;
- no HTTP `DELETE` usage;
- import boundaries (`core` without FastAPI/Qt, `server` without Qt/`app`, `cli` without `server`);
- required live Fabric/REST and web structure paths;
- web icon sprite and English-only UI guards.

### Optional reference tests

Reference-count tests are skipped unless paths are provided:

```powershell
$env:RUN_PBIX = "path\ke\Report.pbix"            # report/model reference numbers
$env:RUN_MODEL_CATALOG = "<Catalog di 01_Model_Overview>"
$env:RUN_LIVE_PBIX = "path\ke\live.pbix"         # live connection case
$env:RUN_DQ_PBIX = "path\ke\directquery.pbix"    # local DirectQuery case
python -m unittest discover -s tests -t .
```

Live model tests (Power BI Desktop open):

```powershell
$env:RUN_LIVE_TESTS = "1"
python -m unittest discover -s tests -t .
```

### Browser smoke tests

```powershell
python -m pip install playwright
python -m playwright install chromium
$env:RUN_WEB_SMOKE = "1"
python -m unittest tests.test_web_smoke -v
```

The smoke suite starts a real uvicorn server and Chromium context, exercises all views including Analysis and Lineage payloads, and checks console errors, overflow, and English-only UI. It is also run by `.github\workflows\web-smoke.yml` for relevant path changes.

## 3. Working Rules

Branching and merging:

- `main` is protected. Never push directly to `main`.
- Create a short-lived branch: `feat/...`, `fix/...`, `chore/...`, or `docs/...`.
- Open a Pull Request; wait for required check `test` (and `smoke` when applicable); squash merge; delete the branch after merge.
- Do not create a `develop` branch unless the contributor count justifies it.

Release rules:

- Version lives only in `core\version.py` (`__version__`).
- For a release, create `chore/release-X.Y.Z`, bump `core\version.py`, and rename the CHANGELOG section `## Belum dirilis` to a dated `## <date> - Rilis X.Y.Z` heading (the release workflow looks for that heading).
- Open a PR, wait for `test`, squash merge, then tag `main` with `vX.Y.Z` and push the tag.
- The release workflow builds the artifacts and publishes the GitHub release with notes from `CHANGELOG.md`.

Repository hygiene:

- Do not commit `*.pbix`, `.env`, `*.db`, `outputs\`, `data\`, or caches.
- Keep generated workbook outputs in `outputs\` only.
- Follow existing line endings (CRLF on Windows) and style conventions.
- Do not edit `templates\tsd.template.html` here; update the upstream `template-tsd` repository and copy it.

## 4. Packaging and Release Build

The Windows package uses PyInstaller **onedir** and ships two executables:

- `BI Tools.exe` — console server that starts the local web UI.
- `bi-tools-cli.exe` — CLI dispatcher.

Required assets are copied next to the executable (`templates\`, `libs\`, `web\`, `rules\`), not into `_internal`, because `core\paths.py` resolves runtime assets from the application folder. The license and notice files (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES.md`) are copied next to the executable as well, and the installer shows the Apache-2.0 license page (`LicenseFile`). `outputs\` and `data\` are created at runtime and must not be bundled.

Local build:

```powershell
python -m pip install -r requirements.txt "pyinstaller==6.22.3"
winget install JRSoftware.InnoSetup
powershell -File packaging\build.ps1
powershell -File packaging\build.ps1 -SkipTests -SkipInstaller
```

If Inno Setup is not in its standard location:

```powershell
$env:BI_TOOLS_ISCC = "path\ke\ISCC.exe"
powershell -File packaging\build.ps1
```

Build outputs:

- `dist\BI Tools\` — application folder
- `dist\BITools-<version>-portable.zip`
- `packaging\Output\BITools-Setup-<version>.exe`

Release assets:

| Asset | Contents |
|---|---|
| `BITools-Setup-<version>.exe` | Inno Setup installer (per-user default, no UAC) |
| `BITools-<version>-portable.zip` | Ready-to-extract application folder |
| `SHA256SUMS.txt` | SHA-256 checksums for both artifacts |

Workflow files:

- `.github\workflows\ci.yml` — flake8 + unit tests on push/PR.
- `.github\workflows\web-smoke.yml` — Playwright smoke tests for web/server changes.
- `.github\workflows\release.yml` — tests, build, installer, checksums, and GitHub release on `v*` tags.

## 5. Packaging Notes

- **Onedir only**: onefile breaks asset discovery via `core\paths.py`.
- **Per-user install**: default location under `%LOCALAPPDATA%\Programs\BI Tools`; all-users install falls back to `%LOCALAPPDATA%\BI Tools` for writable `outputs\`/`data\`.
- **Uninstaller** leaves `outputs\` and `data\` intact.
- **Chromium** (~150 MB) is not bundled. Capture downloads it to `%LOCALAPPDATA%\ms-playwright` on first use (unless disabled), or via `bi-tools-cli install-browser` / installer task.
- **Mark of the Web**: downloaded portable ZIPs carry `Zone.Identifier`. The app unblocks required .NET DLLs before first XMLA use. If the folder is read-only, run once:
  ```powershell
  Get-ChildItem -Recurse -Path "<app folder>" | Unblock-File
  ```
  Or unblock the ZIP before extracting, or use the installer.
- **Unsigned binaries**: SmartScreen may warn on first launch. Windows 11 **Smart App Control** can block `bi-tools-cli.exe` (`WinError 4551`) when launching XMLA/TOM/Compare/Partition workers. `Unblock-File` does not fix Smart App Control; use a signed build or an IT allow policy.
- **DLLs**: `libs\Microsoft.AnalysisServices.AdomdClient.dll` (ADOMD 19.120.1.0) and `libs\tom\` (TOM/MSAL net472) must stay side-by-side; versions are pinned for interactive login behavior. Microsoft Analysis Services/MSAL DLLs remain under Microsoft license terms.

## License

Repository code is licensed under the **Apache License 2.0** (`LICENSE`); the
copyright notice is in `NOTICE` (Bayu Okta Krisdianto). Third-party components
keep their own licenses listed in `THIRD_PARTY_NOTICES.md` and the vendor
license files under `web/vendor/`. Do not remove those notices or add
third-party assets with incompatible terms.

## 6. Code Organization Pointers

- `core\` — pure logic and clients; no UI, printing, or CLI parsing.
- `server\` — FastAPI app, jobs/SSE, presenters, API routes, security, settings store.
- `cli\` — argparse commands and internal workers.
- `web\` — static HTML/CSS/ES modules; see `web\ARCHITECTURE.md`.
- `tests\` — unit tests and architecture/icon/English-only guards.

When adding features:

1. Put reusable logic in `core\` with tests.
2. Keep web/CLI input validation in `core\requests.py` or presenters.
3. Add or update documentation in the appropriate file (`docs\USER_GUIDE.md`, `docs\CLI_REFERENCE.md`, `docs\ARCHITECTURE.md`, `CHANGELOG.md`).
4. Run unit tests, flake8, and smoke tests when touching `web\` or UI-facing server code.
