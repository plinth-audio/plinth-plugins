# ShazamIO plugin

Recognizes music via Shazam using [ShazamIO](https://github.com/shazamio/ShazamIO). **Unofficial** – Shazam may
change or block this access at any time; the stand then keeps working normally without recognition. Not
affiliated with Shazam or Apple.

- The recording (10 s, 16 kHz mono) is turned into a fingerprint on the stand (`shazamio-core`); only the
  fingerprint is sent to Shazam.
- At most one request every 30 s, few retries on server errors, 25 s timeout.
- The stand installs the packages from `requirements.txt` itself (about 7 packages, ready-made wheels for
  arm64 / Python 3.11).

Install: in the web interface under **Plugins → Catalog** click "Install", then select it under **Music
recognition**.

Check and pack it yourself (from the `app/` folder of the `plinth` repository):

```bash
python -m plinth.plugins check ../../plinth-plugins/plugins/shazam
python -m plinth.plugins pack ../../plinth-plugins/plugins/shazam
```
