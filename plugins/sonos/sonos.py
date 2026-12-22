"""Title source Sonos: asks the speakers in the home network what is playing.

Sonos players answer simple UPnP/SOAP requests on port 1400 – no account, no cloud. This interface is not officially
documented, but has been used by many projects for years. It can be switched off in the Sonos app
("Connection Security"); then no speaker answers here. The plugin only reads, it never controls anything.

Reported while streaming (Spotify Connect, AirPlay, Sonos queue): title, artist, album, cover, length, position.
Radio: usually only a title. Line-in and TV: nothing → the stand recognizes by sound.
"""
from __future__ import annotations

import re
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html import escape
from urllib.parse import urljoin, urlsplit

from plinth.recognition import Track
from plinth.settings import Setting
from plinth.tracksource import NowPlaying, SourceError, TrackSource

TIMEOUT = 3               # s per request
MAX_ANSWER = 1024 * 1024
TOPOLOGY_EVERY = 10.0     # s: groups and rooms can change at any time
SSDP = ("239.255.255.250", 1900)
SEARCH = "urn:schemas-upnp-org:device:ZonePlayer:1"
NOT_KNOWN = ("x-rincon-stream:", "x-sonos-htastream:")      # line-in, TV: plays, but nobody knows what
RADIO = ("x-rincon-mp3radio:", "x-sonosapi-stream:", "x-sonosapi-radio:", "x-sonosapi-hls:", "aac:", "hls-radio:")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _fields(xml: str) -> dict[str, str]:
    """All elements with text: {name without namespace: text}. The first one wins."""
    out: dict[str, str] = {}
    try:
        for e in ET.fromstring(xml).iter():
            if e.text and e.text.strip():
                out.setdefault(_local(e.tag), e.text.strip())
    except ET.ParseError:
        pass
    return out


def seconds(text: str) -> float:
    """"0:03:36" → 216.0, anything else → -1."""
    m = re.fullmatch(r"(\d+):(\d\d):(\d\d)(?:\.\d+)?", text or "")
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else -1.0


def stream_title(content: str) -> tuple[str, str]:
    """Title line of a radio station → (title, artist)."""
    if "TITLE " in content and "|" in content:              # "TYPE=SNG|TITLE Song|ARTIST Someone|ALBUM …"
        parts = dict(p.split(" ", 1) for p in content.split("|") if " " in p)
        return parts.get("TITLE", "").strip(), parts.get("ARTIST", "").strip()
    artist, sep, title = content.partition(" - ")
    return (title.strip(), artist.strip()) if sep else ("", "")     # without artist it is mostly the station or an ad


def soap(ip: str, path: str, service: str, action: str, args: dict | None = None) -> dict[str, str]:
    body = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in (args or {}).items())
    urn = f"urn:schemas-upnp-org:service:{service}:1"
    data = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{urn}">{body}</u:{action}></s:Body></s:Envelope>')
    req = urllib.request.Request(f"http://{ip}:1400{path}", data.encode(),
                                 {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{urn}#{action}"'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return _fields(r.read(MAX_ANSWER).decode("utf-8", "replace"))


def discover(wait: float = 1.2) -> list[str]:
    """Addresses of the players that answer the search in the network."""
    msg = (f"M-SEARCH * HTTP/1.1\r\nHOST: {SSDP[0]}:{SSDP[1]}\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\n"
           f"ST: {SEARCH}\r\n\r\n").encode()
    found: list[str] = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(2):                                    # Wi-Fi likes to lose single packets
            for host in (SSDP[0], "255.255.255.255"):
                try:
                    s.sendto(msg, (host, SSDP[1]))
                except OSError:
                    pass
            end = time.monotonic() + wait
            while (left := end - time.monotonic()) > 0:
                s.settimeout(left)
                try:
                    data, addr = s.recvfrom(4096)
                except OSError:
                    break
                if b"ZonePlayer" in data and addr[0] not in found:
                    found.append(addr[0])
            if found:
                break
    return found


def rooms_from(state: str) -> dict[str, str]:
    """Zone group state → {room name: address of the player that leads its group}."""
    out: dict[str, str] = {}
    root = ET.fromstring(state)
    for group in (e for e in root.iter() if _local(e.tag) == "ZoneGroup"):
        members = [m for m in group if _local(m.tag) == "ZoneGroupMember"]
        leader = next((m for m in members if m.get("UUID") == group.get("Coordinator")), None)
        ip = urlsplit(leader.get("Location", "")).hostname if leader is not None else None
        for m in members:
            if ip and m.get("Invisible") != "1" and m.get("ZoneName"):      # invisible: sub, second speaker of a pair
                out[m.get("ZoneName")] = ip
    return out


class SonosSource(TrackSource):
    id = "sonos"
    name = "Sonos"
    description = "Your Sonos speaker reports what is playing. Without an account, only in your home network."
    poll_seconds = 2.0
    settings_schema = [
        Setting("room", "Room", "text", "", max=100,
                help="Which speaker to follow. \"Automatic\" takes the one that is playing something."),
    ]

    def __init__(self, settings):
        super().__init__(settings)
        self._ips: list[str] = []             # players that answered before
        self._rooms: dict[str, str] = {}
        self._rooms_at = -1e9
        self._last = ""                       # automatic: address of the player whose title is shown

    # ---------- rooms ----------
    def _update_rooms(self):
        for fresh in (False, True):           # first the known players, then search again
            for ip in (discover() if fresh else self._ips):
                try:
                    state = soap(ip, "/ZoneGroupTopology/Control", "ZoneGroupTopology", "GetZoneGroupState")
                    rooms = rooms_from(state.get("ZoneGroupState", ""))
                except (OSError, ET.ParseError):
                    continue
                if rooms:
                    self._rooms, self._rooms_at = rooms, time.monotonic()
                    self._ips = list(dict.fromkeys([ip, *rooms.values()]))
                    return
        self._rooms_at = -1e9
        raise SourceError("No Sonos speaker found. Are the stand and the speaker in the same network?")

    def choices(self, key):
        self._update_rooms()
        return [("", "Automatic"), *((r, r) for r in sorted(self._rooms, key=str.casefold))]

    # ---------- what is playing? ----------
    def poll(self):
        if time.monotonic() - self._rooms_at > TOPOLOGY_EVERY:
            self._update_rooms()
        room = self.setting("room")
        if room:
            if room not in self._rooms:
                self._rooms_at = -1e9
                raise SourceError(f"The Sonos speaker \"{room}\" is not reachable.")
            try:
                return self._ask(self._rooms[room], room)
            except OSError:
                self._rooms_at = -1e9
                raise SourceError(f"The Sonos speaker \"{room}\" is not reachable.")
        # automatic: stick with the player shown last, otherwise the first one that knows a title
        players: dict[str, str] = {}
        for name, ip in self._rooms.items():
            players.setdefault(ip, name)
        best = None
        for ip in sorted(players, key=lambda ip: ip != self._last):
            try:
                r = self._ask(ip, players[ip])
            except OSError:
                self._rooms_at = -1e9
                continue
            if r and r.playing and r.track:
                self._last = ip
                return r
            if r and r.playing:
                best = best or r
        return best

    def _ask(self, ip: str, place: str) -> NowPlaying | None:
        def av(action):
            return soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", action, {"InstanceID": 0})

        state = av("GetTransportInfo").get("CurrentTransportState", "")
        if state not in ("PLAYING", "TRANSITIONING"):
            return NowPlaying(False, None, place)
        info = av("GetPositionInfo")
        return NowPlaying(True, self.track_from(info, ip), place)

    @staticmethod
    def track_from(info: dict[str, str], ip: str) -> Track | None:
        uri = info.get("TrackURI", "")
        meta = info.get("TrackMetaData", "")
        if uri.startswith(NOT_KNOWN) or not meta.startswith("<"):
            return None
        d = _fields(meta)
        title, artist = d.get("title", ""), d.get("creator", "")
        radio = uri.startswith(RADIO)
        if radio:
            title, artist = stream_title(d.get("streamContent", ""))
        if not title:
            return None
        cover = d.get("albumArtURI", "")
        if cover:
            cover = urljoin(f"http://{ip}:1400/", cover)
        track = Track(title, artist, d.get("album", ""), cover_url=cover)
        if not radio:
            position, duration = seconds(info.get("RelTime", "")), seconds(info.get("TrackDuration", ""))
            if duration > 0:
                track.duration = duration
            if position >= 0:
                track.position = position + 0.5          # whole seconds: on average half a second has passed
        return track
