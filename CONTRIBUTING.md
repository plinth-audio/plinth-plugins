# Contributing a plugin

Everything in `plugins/` appears in the **catalog** of every stand's web interface (Plugins → Catalog) and can be
installed there with one click. The catalog is built and published automatically as soon as a change lands on
`main` (workflow "Catalog", release `catalog`).

## Steps

1. Write your plugin and test it on your computer. How to write views and recognition services is explained in
   the [plinth documentation](https://github.com/plinth-audio/plinth). Check it with the stand software:
   ```bash
   cd ../plinth/app
   ../.venv/bin/python -m plinth.plugins check ../../plinth-plugins/plugins/my-plugin
   ```
2. Add a folder `plugins/<id>/` – **folder name = `id`** from `plugin.json`. Inside: `plugin.json`, your `.py`
   files, optionally `requirements.txt` and a short `README.md`.
3. Use a `version` like `1.2.3`. Raise it with every later change, otherwise the check rejects it (stands would
   never get the change).
4. Open a pull request. The check "Check plugins" runs automatically; its report is in the run under **Summary**.

## What is checked

- The same as an upload on a stand: install packages, import, let every view draw a few frames, create the
  recognition services (no network access in `__init__`).
- Every extra package is available as a **ready-made wheel for the Pi** (Linux arm64, Python 3.11) – nothing that
  has to be compiled.
- At most 2 MB, unique `id`, valid version, version raised when the plugin changed.
- Marked for review (not forbidden): network, starting programs, `eval`/`exec`, deleting files, system files.

## Rules for inclusion

- A clear name and a one-sentence description in English; `author` filled in.
- No credentials in the code. If a service needs a key, make it a setting with `secret=True`.
- If a recognition service sends audio, or data derived from it, anywhere: `sends_audio = True` and an honest
  `privacy` text.
- No telemetry, no downloading code from the internet, no changes outside your own folder.
- Runs smoothly on a Pi Zero 2: try demanding views on a Pi first (the check reports slow views).

A plugin is only included after its code has been read and the pull request merged. The automatic check does not
replace reading the code.

## Official or community

`plugins/catalog-config.json` → `"official"` lists the project's own plugins. All others appear as
**community**; the web interface asks once before installing one.

## Build without GitHub

```bash
python3 tools/catalog.py --check                       # check only
python3 tools/catalog.py --repo owner/name --out dist  # build catalog.json + zips
```

Both need the stand software next to this repository (`../plinth`) or `PLINTH_APP` pointing to its `app/` folder,
and its Python environment. A stand reads a different catalog with `PLINTH_CATALOG_URL=…/catalog.json` (for
testing also `http://127.0.0.1:…`).

## Contributor agreement

plinth is free for noncommercial use, and the author grants commercial licenses on request. To keep that possible,
every contribution must be licensable under the same terms. By opening a pull request you agree that:

- you wrote the contribution yourself, or have the right to submit it;
- your contribution is licensed under the license of this repository, unless your plugin folder contains its own
  `LICENSE` file; and
- you grant the author (GitHub user jpntacobill) a perpetual, worldwide, royalty-free right to use, change and relicense
  your contribution, including under commercial licenses.

You keep the copyright to your contribution. A bot will ask you to confirm this once on your first pull request.
