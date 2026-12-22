# Sonos plugin

Title source for [plinth](https://github.com/plinth-audio/plinth): asks your Sonos speaker what is playing and shows
title, artist, album, cover and progress. No account, no cloud – only requests inside your home network. Not
affiliated with Sonos.

- Works while streaming, tested with Spotify Connect and Apple Music over AirPlay. Radio only if the station sends
  artist and title.
- Line-in and TV: the speaker does not know the title. The stand then recognizes by sound, if a recognition service
  is switched on.
- Finds the speakers by itself (SSDP) and asks every 2 seconds on port 1400 (UPnP). It only reads and never controls
  anything.
- This access is **not officially documented** by Sonos and can be switched off in the Sonos app (UPnP in the security
  settings). The stand keeps working normally then.

Needs plinth with plugin interface 3 (newer than v0.1.3).

Install: in the web interface under **Plugins → Catalog** click "Install", then choose it under **Music → Music
recognition → Title from the speaker**.
