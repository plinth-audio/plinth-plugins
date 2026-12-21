"""Recognition service ShazamIO.

ShazamIO (https://github.com/shazamio/ShazamIO) turns the snippet into a fingerprint and sends it to the
Shazam servers. This is **not an official interface**: Shazam may change or block it at any time. That is why
the service asks sparingly (at most every 30 s) and can be replaced by another one at any time.
"""
from __future__ import annotations

import asyncio
import json
import re
import urllib.request

from plinth.recognition import Recognizer, RecognizerError, Track, to_wav
from plinth.settings import Setting

TIMEOUT = 25          # seconds for a whole request
LOOKUP_TIMEOUT = 5    # seconds for the song length lookup at Apple


def _meta(track: dict, key: str) -> str:
    for sec in track.get("sections") or []:
        for m in sec.get("metadata") or []:
            if str(m.get("title", "")).lower() == key:
                return str(m.get("text") or "")
    return ""


def apple_id(track: dict) -> str:
    """Apple Music id of the song from the Shazam response (for the length), otherwise ""."""
    hub = track.get("hub") or {}
    actions = list(hub.get("actions") or [])
    for opt in hub.get("options") or []:
        actions += opt.get("actions") or []
    for a in actions:
        aid = str(a.get("id") or "")
        if re.fullmatch(r"\d{5,15}", aid) and ("apple" in str(a.get("type", "")).lower()
                                                or "apple" in str(a.get("name", "")).lower()):
            return aid
    return ""


def position(out: dict, snippet: float) -> float:
    """Position in the song at the end of the snippet. Shazam reports in matches[].offset where the snippet starts."""
    try:
        return float(out["matches"][0]["offset"]) + snippet
    except (KeyError, IndexError, TypeError, ValueError):
        return -1.0


def parse(out: dict, snippet: float = 0.0) -> Track | None:
    """Shazam response → Track (or None if nothing was recognized)."""
    track = (out or {}).get("track")
    if not track or not track.get("title"):
        return None
    images = track.get("images") or {}
    return Track(
        position=position(out, snippet),
        title=track.get("title", ""),
        artist=track.get("subtitle", ""),
        album=_meta(track, "album"),
        year=_meta(track, "released"),
        cover_url=images.get("coverarthq") or images.get("coverart") or "",
        key=str(track.get("key") or ""),
        link=track.get("url") or "",
    )


class ShazamRecognizer(Recognizer):
    id = "shazam"
    name = "ShazamIO"
    description = "Recognizes almost any song via Shazam. Unofficial – may stop working at some point."
    privacy = ("The recording is turned into a fingerprint on the stand; only the fingerprint is sent to "
               "Shazam's servers (Apple). For recognized songs, the stand also asks Apple's public iTunes search "
               "for the song length (only the track id, no audio). The access is unofficial "
               "(ShazamIO) and not approved by Apple.")
    sends_audio = True
    fingerprint_only = True          # only the fingerprint leaves the stand – may also ask while people talk nearby
    min_interval = 30
    min_spacing = 10                 # even three requests within a few seconds can trigger throttling (429)
    snippet_seconds = 10
    first_snippet_seconds = 5        # new song: try with 5 s first (usually works), otherwise 10 s
    samplerate = 16000
    settings_schema = [
        Setting("language", "Language of song details", "choice", "en-US",
                options=[("en-US", "English"), ("de-DE", "German")],
                help="Shazam returns details such as genre and album in this language."),
    ]

    _limited = 0    # throttling events in a row

    def recognize(self, audio):
        try:
            from aiohttp_retry import ExponentialRetry
            from shazamio import HTTPClient, Shazam
        except ImportError as e:     # packages missing (the stand should have installed them)
            raise RecognizerError(f"ShazamIO is not installed ({e.name}).")
        wav = to_wav(audio, self.samplerate)
        lang = self.setting("language")
        country = lang.split("-")[-1]

        async def ask():
            # few retries: better ask again later than flood Shazam with requests
            client = HTTPClient(retry_options=ExponentialRetry(attempts=2, max_timeout=10, statuses={500, 502, 503}))
            shazam = Shazam(language=lang, endpoint_country=country, http_client=client)
            try:
                return await asyncio.wait_for(shazam.recognize(wav), TIMEOUT)
            finally:
                await client.close()

        try:
            out = asyncio.run(ask())
        except asyncio.TimeoutError:
            raise RecognizerError("Shazam is not responding (timeout).")
        except OSError as e:
            raise RecognizerError(f"Shazam not reachable – is the stand connected to the internet? ({e})")
        except Exception as e:      # Shazam changed something, throttled us (429) or similar
            text = str(e)
            if type(e).__name__ == "RateLimited" or "429" in text or "rate limit" in text.lower():
                # throttling (counted per internet connection): longer pause that grows with each repeat
                self._limited += 1
                minutes = min(30, 5 * 2 ** (self._limited - 1))
                err = RecognizerError(f"Shazam is slowing down requests (too many). Next try in {minutes} minutes.")
                err.retry_after = minutes * 60     # as an attribute: older stands simply ignore it
                raise err
            raise RecognizerError(f"Shazam reported an error ({type(e).__name__}: {text[:120]}).")
        self._limited = 0
        try:                         # Shazam itself names a wait time until the next request (usually 7 s)
            self.wait_hint = float(out.get("retryms", 0)) / 1000
        except (TypeError, ValueError, AttributeError):
            self.wait_hint = 0.0
        result = parse(out, len(audio) / self.samplerate)
        if result is not None:
            result.duration = self.duration(apple_id(out["track"]))
        return result

    def duration(self, aid: str) -> float:
        """Song length via Apple's public iTunes search (only the track id goes to Apple). 0 = unknown."""
        if not aid:
            return 0.0
        cache = self.__dict__.setdefault("_durations", {})
        if aid not in cache:
            try:
                req = urllib.request.Request(f"https://itunes.apple.com/lookup?id={aid}",
                                             headers={"User-Agent": "plinth"})
                with urllib.request.urlopen(req, timeout=LOOKUP_TIMEOUT) as r:
                    data = json.loads(r.read(256 * 1024))
                ms = next((x.get("trackTimeMillis") for x in data.get("results") or [] if x.get("trackTimeMillis")), 0)
                cache[aid] = float(ms) / 1000
            except (OSError, ValueError):
                return 0.0           # don't cache: try again next time
            if len(cache) > 200:
                cache.pop(next(iter(cache)))
        return cache[aid]
