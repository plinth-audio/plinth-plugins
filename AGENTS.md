# AGENTS.md – plinth plugin catalog

Notes for AI coding agents (and humans) working in this repository. Read [README.md](README.md) and
[CONTRIBUTING.md](CONTRIBUTING.md) first.

## What this is
The catalog of plugins that a plinth stand can install with one click. A plugin can contain **widgets**
(subclasses of `View`) and/or **recognition services** (subclasses of `Recognizer`); both APIs live in the software
repo `plinth-audio/plinth` (`app/plinth/views/base.py`, `app/plinth/recognition.py`).

| Path | Role |
|---|---|
| `plugins/<id>/plugin.json` | Manifest: `id` (= folder name), `name`, `version`, `api_version`, `author`, `description` |
| `plugins/<id>/*.py` | Plugin code |
| `plugins/<id>/requirements.txt` | Optional extra packages (wheels only, must exist for `aarch64`) |
| `plugins/catalog-config.json` | Ids marked **official**; everything else is **community** |
| `tools/catalog.py` | Checks plugins like a stand would and builds `catalog.json` + one zip per plugin |
| `.github/workflows/plugins-check.yml` | Runs the check on pull requests and writes a review report |
| `.github/workflows/catalog.yml` | Builds the catalog on push to `main` and uploads it to the release `catalog` |

## Check locally
`tools/catalog.py` imports the stand's code. Clone `plinth` next to this repo (or set `PLINTH_APP` to its `app/`
folder) and use a venv with its requirements:
```bash
python3.11 -m venv .venv && .venv/bin/pip install -r ../plinth/app/requirements.txt
.venv/bin/python tools/catalog.py --check
```
It must end with `OK: N plugins checked.` The first run downloads the plugins' packages.

## Rules for changing or adding a plugin
- **Bump `version`** in `plugin.json` with every change to a plugin (the check compares with the published catalog).
- Set `api_version` to the lowest stand API the plugin needs.
- Never block the stand's render loop: no network or heavy work in `draw()`; recognition runs in the service thread.
  Import heavy packages lazily (inside the function that needs them).
- Keep secrets out of the repo. Settings marked secret are stored on the stand with mode 600.
- A service that sends audio (or fingerprints) to the internet must say so (`sends_audio`) so the stand asks
  the user first. Respect rate limits (`min_interval`, `RecognizerError.retry_after`).
- `shazam` uses an **unofficial** interface; keep the disclaimer in its README and description.
- `sonos` uses an **undocumented** local interface and only reads: never add commands that control the speaker.
- English everywhere (code, comments, UI labels, docs).
- Stored ids (`id`, setting keys, option values) never change once published: users' settings depend on them.

## Licence
PolyForm Noncommercial 1.0.0, unless a plugin folder has its own `LICENSE`. Source-available, not "open source".
Contributions need the agreement in [CONTRIBUTING.md](CONTRIBUTING.md).
