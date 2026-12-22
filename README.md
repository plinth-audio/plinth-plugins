<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/plinth-audio/plinth/main/docs/assets/logo/logo-dark.svg">
  <img src="https://raw.githubusercontent.com/plinth-audio/plinth/main/docs/assets/logo/logo-light.svg" alt="plinth" width="200">
</picture>

# plinth – plugin catalog

Plugins for [plinth](https://github.com/plinth-audio/plinth), the record stand that listens. Every stand can
install plugins from this catalog with one click (web interface → Plugins → Catalog).

[![Plugins](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fgithub.com%2Fplinth-audio%2Fplinth-plugins%2Freleases%2Fdownload%2Fcatalog%2Fcatalog.json&query=%24.plugins.length&label=plugins%20in%20catalog)](https://github.com/plinth-audio/plinth-plugins/releases/tag/catalog)
[![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial-blue)](LICENSE.md)


| Plugin | What it does |
|---|---|
| [`shazam`](plugins/shazam/) | Song recognition via ShazamIO. Uses an **unofficial** Shazam interface: it may stop working at any time and is not affiliated with Shazam or Apple. Sends short audio snippets (as fingerprints) to Shazam. |
| [`sonos`](plugins/sonos/) | Shows title, cover and progress of what your Sonos speaker is playing. Only asks the speakers in your home network, no account. Not officially documented by Sonos and not affiliated with it. |

## How it works

- Each plugin is a folder `plugins/<id>/` with a `plugin.json`, Python files and an optional `requirements.txt`.
- On every pull request, `tools/catalog.py --check` installs and tests each plugin the way a stand would and writes
  a review report. The maintainer reads the code before merging.
- On every push to `main`, the catalog (`catalog.json` plus one zip per plugin) is built and attached to the
  release `catalog`. Stands read it from there.
- Plugins listed in `plugins/catalog-config.json` are marked **official**; all others appear as **community**.

To test locally, clone [plinth](https://github.com/plinth-audio/plinth) next to this repository and run
`python3 tools/catalog.py --check`.

## License

Plugins in this repository are free for noncommercial use under [PolyForm Noncommercial 1.0.0](LICENSE.md),
unless a plugin folder contains its own `LICENSE` file. Commercial use: see [COMMERCIAL.md](COMMERCIAL.md).
