#!/usr/bin/env python3
"""Build the plugin catalog, or check contributions.

  python3 tools/catalog.py --out dist                      build: dist/catalog.json + dist/<id>-<version>.zip
  python3 tools/catalog.py --check [--published URL|FILE]  check only (for pull requests), report as Markdown

Source: the folders plugins/<id>/ in this repo (plugin.json, .py, optional requirements.txt).
Each plugin is checked the way a stand checks an upload (install packages, import, draw views,
create recognition services). In addition:
- version must look like 1.2.3; if the content changed compared to the published catalog, the version
  must go up (otherwise stands would never get the change).
- Review hints: network access, subprocesses, eval/exec etc. (not forbidden, only marked).

"Official" are the ids in plugins/catalog-config.json → "official". Everything else appears as "community".
The zip files are reproducible (fixed timestamps): same content = same checksum.
Used by .github/workflows/catalog.yml (build + publish) and plugins-check.yml (pull requests).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The check uses the stand software (repo "plinth"): its app/ folder via PLINTH_APP, otherwise a
# checkout next to this repo (../plinth/app – that is how it is laid out locally and in the workflows).
APP = os.environ.get("PLINTH_APP") or os.path.join(os.path.dirname(REPO_ROOT), "plinth", "app")
if not os.path.isdir(os.path.join(APP, "plinth")):
    sys.exit(f"Software not found at {APP} – set PLINTH_APP to the app/ folder of the repo \"plinth\"")
sys.path.insert(0, APP)

from plinth import plugin_deps                     # noqa: E402
from plinth.plugins import MAX_UPLOAD, PluginError, _clean_manifest   # noqa: E402

TAG = "catalog"
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
SKIP = {"__pycache__", ".DS_Store", ".git"}
REVIEW_HINTS = [
    (r"\b(urllib|requests|httpx|aiohttp|socket|http\.client|websocket)", "network"),
    (r"\b(subprocess|os\.system|os\.popen|pty)\b", "starts programs"),
    (r"\b(eval|exec|compile|__import__)\s*\(", "runs code from text"),
    (r"\b(ctypes|cffi)\b", "accesses C libraries"),
    (r"\b(shutil\.rmtree|os\.remove|os\.unlink)\b", "deletes files"),
    (r"(base64|codecs\.decode|zlib\.decompress)", "unpacks/obfuscates data"),
    (r"(/etc/|/boot/|sudo|\.ssh|auth\.json|recognition\.json)", "touches system files or credentials"),
]


def files_of(src: str) -> list[str]:
    out = []
    for base, dirs, files in os.walk(src):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted(files):
            if name in SKIP or name.endswith(".pyc"):
                continue
            out.append(os.path.relpath(os.path.join(base, name), src))
    return out


def pack(src: str, pid: str) -> bytes:
    """Reproducible zip: folder <id>/ … with fixed timestamps."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in files_of(src):
            info = zipfile.ZipInfo(f"{pid}/{rel}", date_time=(2020, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(os.path.join(src, rel), "rb") as f:
                zf.writestr(info, f.read())
    return buf.getvalue()


def review_hints(src: str) -> list[str]:
    found = []
    for rel in files_of(src):
        if not rel.endswith(".py"):
            continue
        with open(os.path.join(src, rel), encoding="utf-8", errors="replace") as f:
            for no, line in enumerate(f, 1):
                for pat, what in REVIEW_HINTS:
                    if re.search(pat, line):
                        found.append(f"`{rel}:{no}` {what}: `{line.strip()[:100]}`")
    return found


def check_plugin(src: str) -> dict:
    """Like an upload: packages into a temporary folder, then the check in a separate process."""
    with tempfile.TemporaryDirectory(prefix="catalog-") as tmp:
        deps = os.path.join(tmp, "deps")
        pins = plugin_deps.install(src, deps, lambda m: print(f"    {m}", flush=True))
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", PYTHONPATH=APP)
        r = subprocess.run([sys.executable, "-m", "plinth.plugins", "check", "--json",
                            "--deps", deps, src], capture_output=True, text=True, timeout=300, env=env)
        try:
            result = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            result = {"ok": False, "message": "Check returned no result", "detail": r.stderr[-2000:]}
        result["packages"] = pins
        return result


PI_PLATFORMS = ["manylinux2014_aarch64", "manylinux_2_28_aarch64", "manylinux_2_34_aarch64",
                "manylinux_2_36_aarch64"]      # Raspberry Pi OS Bookworm 64-bit: glibc 2.36


def check_pi_wheels(pins: list[str]) -> str | None:
    """Is every package available as a ready-made wheel for the Pi (arm64, Python 3.11)? Otherwise an error message."""
    if not pins:
        return None
    with tempfile.TemporaryDirectory(prefix="catalog-wheels-") as tmp:
        cmd = [sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
               "--python-version", "3.11", "--implementation", "cp", "-d", tmp]
        for plat in PI_PLATFORMS:
            cmd += ["--platform", plat]
        r = subprocess.run(cmd + pins, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        m = re.search(r"No matching distribution found for (\S+)", r.stderr)
        return (f"no ready-made package for the Pi (arm64, Python 3.11): {m.group(1)}" if m
                else f"packages for the Pi cannot be downloaded: {r.stderr.strip()[-300:]}")
    return None


def load_published(src: str | None) -> dict:
    if not src:
        return {}
    try:
        if src.startswith(("https://", "http://")):
            with urllib.request.urlopen(src, timeout=20) as r:
                data = json.load(r)
        else:
            with open(src, encoding="utf-8") as f:
                data = json.load(f)
    except Exception as e:  # noqa: BLE001 – first run: no catalog published yet
        print(f"Note: published catalog not readable ({e}) – skipping the version comparison.")
        return {}
    return {p["id"]: p for p in data.get("plugins", [])}


def vkey(v: str):
    return tuple(int(x) for x in v.split("."))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--plugins", default=os.path.join(REPO_ROOT, "plugins"))
    p.add_argument("--out", default=os.path.join(REPO_ROOT, "dist"))
    p.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    p.add_argument("--check", action="store_true", help="check only, write nothing (except --report)")
    p.add_argument("--published", help="published catalog.json (URL or file) for the version comparison")
    p.add_argument("--report", help="write a Markdown report here (e.g. $GITHUB_STEP_SUMMARY)")
    a = p.parse_args()

    if not a.check and not a.repo:
        sys.exit("--repo owner/name missing (the download URLs are built from it)")
    try:
        with open(os.path.join(a.plugins, "catalog-config.json"), encoding="utf-8") as f:
            official = set(json.load(f).get("official", []))
    except FileNotFoundError:
        official = set()
    published = load_published(a.published)

    entries, errors, report = [], [], ["# Plugins – check report", ""]
    for name in sorted(os.listdir(a.plugins)):
        src = os.path.join(a.plugins, name)
        if not os.path.isfile(os.path.join(src, "plugin.json")):
            continue
        print(f"== {name}")
        try:
            with open(os.path.join(src, "plugin.json"), encoding="utf-8") as f:
                meta = _clean_manifest(json.load(f))
        except (PluginError, ValueError, OSError) as e:
            errors.append(f"{name}: plugin.json: {e}")
            continue
        pid, ver = meta["id"], meta["version"]
        problems = []
        if pid != name:
            problems.append(f"folder name \"{name}\" must match the id \"{pid}\"")
        if not VERSION_RE.match(ver):
            problems.append(f"version \"{ver}\" must look like 1.2.3")
        data = pack(src, pid)
        sha = hashlib.sha256(data).hexdigest()
        if len(data) > MAX_UPLOAD:
            problems.append(f"too large ({len(data) // 1024} KB, at most {MAX_UPLOAD // 1024} KB)")
        old = published.get(pid)
        if old and old.get("sha256") != sha and VERSION_RE.match(ver) and VERSION_RE.match(old.get("version", "")) \
                and vkey(ver) <= vkey(old["version"]):
            problems.append(f"content changed, but version not raised (published: {old['version']})")
        try:
            result = check_plugin(src)
        except plugin_deps.DepsError as e:
            result = {"ok": False, "message": str(e), "detail": e.detail, "packages": []}
        if not result.get("ok"):
            problems.append(result.get("message", "check failed"))
        elif (err := check_pi_wheels(result.get("packages", []))):
            problems.append(err)
        elif not result.get("effects") and not result.get("recognizers") and not result.get("sources"):
            problems.append("contains no view, no recognition service and no title source")

        hints = review_hints(src)
        state = "❌" if problems else ("🆕" if not old else ("⬆️" if old.get("sha256") != sha else "✅"))
        report += [f"## {state} {meta['name']} ({pid} {ver})", "",
                   f"- {'Official' if pid in official else 'Community'}, by {meta['author'] or '–'}",
                   f"- Views: {', '.join(e['name'] for e in result.get('effects', [])) or '–'}",
                   f"- Recognition: {', '.join(r['name'] + (' (sends audio)' if r.get('sends_audio') else '') for r in result.get('recognizers', [])) or '–'}",
                   f"- Title sources: {', '.join(r['name'] for r in result.get('sources', [])) or '–'}",
                   f"- Extra packages: {', '.join(result.get('packages', [])) or '–'}",
                   f"- Files: {', '.join(files_of(src))}"]
        report += [f"- **Error:** {x}" for x in problems]
        if hints:
            report += ["", "<details><summary>Marked for review</summary>", ""] + [f"- {h}" for h in hints] \
                + ["", "</details>"]
        report.append("")
        if problems:
            errors += [f"{pid}: {x}" for x in problems]
            continue
        entries.append({
            **meta,
            "official": pid in official,
            "url": f"https://github.com/{a.repo}/releases/download/{TAG}/{pid}-{ver}.zip",
            "file": f"{pid}-{ver}.zip",
            "sha256": sha,
            "size": len(data),
            "views": [e["name"] for e in result.get("effects", [])],
            "recognizers": [{"name": r["name"], "sends_audio": r.get("sends_audio", True)}
                            for r in result.get("recognizers", [])],
            "sources": [r["name"] for r in result.get("sources", [])],
            "requirements": plugin_deps.read_requirements(src),
            "_data": data,
        })

    if a.report:
        with open(a.report, "a", encoding="utf-8") as f:
            f.write("\n".join(report) + "\n")
    if errors:
        print("\nERRORS:\n  " + "\n  ".join(errors))
        sys.exit(1)
    if a.check:
        print(f"\nOK: {len(entries)} plugins checked.")
        return
    os.makedirs(a.out, exist_ok=True)
    for e in entries:
        with open(os.path.join(a.out, e["file"]), "wb") as f:
            f.write(e.pop("_data"))
    catalog = {"format": 1, "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "plugins": entries}
    with open(os.path.join(a.out, "catalog.json"), "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
    print(f"\nCatalog with {len(entries)} plugins in {a.out}")


if __name__ == "__main__":
    main()
