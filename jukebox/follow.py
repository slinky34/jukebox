"""Playlists that keep up with one on Spotify, Apple Music or Deezer.

Every few hours the original is read again. Songs new there are added here (or wait until
Plex has them), and songs taken out there are taken out here. What people change here stays:
a song they removed doesn't come back, and one they added themselves is never touched.
"""
from __future__ import annotations

import json
import logging
import threading
import time

from . import external
from .matching import best_match, clean_title, fold

log = logging.getLogger("jukebox.follow")


def ident(song):
    """The same song, whenever it's read again."""
    return f"{fold(clean_title(song['title']))}|{fold(song.get('artist') or '')}"


class Follower:
    def __init__(self, db, importer, cfg, notify=lambda msg: None, kick=lambda: None):
        self.db, self.importer, self.cfg, self.notify, self.kick = db, importer, cfg, notify, kick
        self.every = max(1, int(cfg.get("follow_hours", 6))) * 3600
        self._stop, self._one = threading.Event(), threading.Lock()

    def begin(self, pid, url, items):
        """Follow `url` from now on. `items` is what the import just read and matched."""
        self.db.set_follow(pid, url, json.dumps({ident(i): (i.get("match") or {}).get("key") for i in items}))

    def refresh(self, f):
        """Returns (added, waiting, removed)."""
        with self._one:
            return self._refresh(f)

    def _refresh(self, f):
        pid = f["playlist_id"]
        try:
            pl = external.fetch_playlist(f["url"], self.cfg)
            if not pl["tracks"]:
                raise external.ImportError_("It looks empty, so nothing was changed.")
        except Exception as e:
            note = str(e) if isinstance(e, external.ImportError_) else f"Couldn't read it ({type(e).__name__})."
            self.db.set_follow_checked(pid, error=note[:300])
            log.info("Couldn't read the original of playlist %s: %s", pid, note)
            return 0, 0, 0
        seen, now, last = json.loads(f["seen"]), {}, None
        added = waiting = removed = 0
        for t in pl["tracks"]:
            i = ident(t)
            if i in now:
                continue
            if i in seen:
                now[i] = seen[i]
            else:
                hit = self.importer.match(t)
                now[i] = hit["key"] if hit else None
                if hit:
                    keys = self.db.playlist_keys(pid)
                    if self.db.add_tracks(pid, [hit], pl["source"], keys.index(last) + 1 if last in keys else None):
                        added += 1
                    else:
                        now[i] = None  # someone here had added it already: it's theirs
                else:
                    self.db.add_wanted(pid, [{**t, "after_key": last}], pl["source"])
                    waiting += 1
            last = now[i] or last
        # When only the start of it can be read, a song that isn't there may still be further on.
        if pl["note"]:
            now = {**seen, **now}
        else:
            for i in seen.keys() - now.keys():
                removed += self._take_out(pid, i, seen[i], pl["source"])
        self.db.set_follow_checked(pid, seen=json.dumps(now), error=None)
        if added or waiting or removed:
            self.kick()
            self.notify({"type": "playlist", "id": pid, "who": pl["source"], "action": "brought the playlist up to date"})
        return added, waiting, removed

    def _take_out(self, pid, i, key, source):
        for w in self.db.wanted_for(pid):
            if ident(w) == i:
                self.db.delete_wanted(w["id"])
                return 1
        if key is None:  # it was waiting, and may have come in since
            title, artist = i.split("|", 1)
            came = [x for x in self.db.get_playlist(pid)["items"] if x["added_by"] == source]
            hit = best_match({"title": title, "artist": artist, "duration": 0}, came)
            key = hit["key"] if hit else None
        return self.db.remove_tracks(pid, [key]) if key else 0

    def start(self):
        threading.Thread(target=self._loop, name="follow", daemon=True).start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(60):
            for f in self.db.follows_due(time.time() - self.every):
                if self._stop.is_set():
                    return
                try:
                    self.refresh(f)
                except Exception:
                    log.exception("Bringing playlist %s up to date failed", f["playlist_id"])
                    self.db.set_follow_checked(f["playlist_id"], error="Something went wrong. It'll be tried again.")
