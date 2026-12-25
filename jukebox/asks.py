"""Asking for music that isn't in Plex: one song, or a whole album.

People who may download get it straight away. Everyone else's requests wait for the server's
owner. With no downloader set up, a yes only means "I'll get it": either way the request is
marked as arrived once the music is in Plex.
"""
from __future__ import annotations

import logging
import time

from . import external
from .downloaders import DownloadError, LoginError, tidy
from .matching import artists, similar

log = logging.getLogger("jukebox.asks")
OPEN = ("pending", "approved", "sent", "failed")
RETRY = ("sent", "failed")  # "sent" too: a download can fail later on, in deemix or Lidarr
MOST_WAITING = 50  # for one person


class AskError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Asks:
    def __init__(self, db, backend, importer, notify=lambda msg: None):
        self.db, self.backend, self.importer, self.notify = db, backend, importer, notify

    def changed(self):
        """Tell open pages to read their list again. It names nothing, as it goes to everyone."""
        self.notify({"type": "requests"})

    def find(self, kind, title, artist, member=None):
        """Something in Plex that is this song or album, or None."""
        if kind == "song":
            return self.importer.match({"title": title, "artist": artist, "duration": 0}, member)
        want = artists(artist)
        for name in [n.strip() for n in artist.split(",") if n.strip()][:2]:
            for t in self.backend.artist_tracks(name, member):
                if similar(t.get("album") or "", title) >= 0.9 and (not want or want & artists(t.get("artist") or "")):
                    return t
        return None

    def search(self, q):
        return {"songs": external.deezer_search(q, 15), "albums": external.deezer_albums(q, 10)}

    def list(self, member):
        return [self.public(a) for a in self.db.asks(None if member.is_owner else member.id)]

    @staticmethod
    def public(a):
        return {k: a[k] for k in ("id", "kind", "title", "artist", "album", "cover", "member", "status", "note", "created_at")}

    def add(self, member, kind, song):
        if self.find(kind, song["title"], song["artist"], member):
            raise AskError(409, "That's already in Plex")
        mine = [a for a in self.db.asks(member.id) if a["status"] in OPEN]
        for a in mine:
            # The clean and the explicit one have the same name, but not the same link.
            other = a["link"] and song.get("link") and a["link"] != song["link"]
            if (a["kind"], a["title"], a["artist"]) == (kind, song["title"], song["artist"]) and not other:
                return a
        if len(mine) >= MOST_WAITING:
            raise AskError(429, "You already have a lot of requests waiting")
        a = self.db.get_ask(self.db.add_ask(member, kind, song))
        if self.importer.can_download(member):
            a = self._send(a, member.title)
        self.changed()
        return a

    def approve(self, aid, owner):
        a = self._open(aid)
        if self.importer.downloader:
            if a["status"] == "failed":
                self.importer.downloader.fresh()
            a = self._send(a, owner.title)
        else:
            self.db.set_ask(aid, status="approved", note=None, decided_by=owner.title)
            a = self.db.get_ask(aid)
        self.changed()
        return a

    def retry(self, aid, owner):
        a = self.db.get_ask(aid)
        if not a:
            raise AskError(404, "No such request")
        if a["status"] not in RETRY:
            raise AskError(409, "That request isn't being downloaded")
        self._fresh()
        a = self._send(a, owner.title)
        self.changed()
        return a

    def retry_all(self, owner):
        """Ask again for everything that failed, or was sent and never arrived."""
        self._fresh()
        sent = failed = 0
        try:
            for a in self.db.asks():
                if a["status"] not in RETRY:
                    continue
                try:
                    self._request(a, owner.title)
                    sent += 1
                except LoginError as e:  # the rest would fail the same way
                    raise AskError(502, str(e))
                except DownloadError:
                    failed += 1
        finally:
            self.changed()
        return {"sent": sent, "failed": failed}

    def _fresh(self):
        if not self.importer.downloader:
            raise AskError(409, "No downloader is set up")
        self.importer.downloader.fresh()

    def decline(self, aid, owner):
        self._open(aid)
        self.db.set_ask(aid, status="declined", note=None, decided_by=owner.title)
        self.changed()
        return self.db.get_ask(aid)

    def _open(self, aid):
        a = self.db.get_ask(aid)
        if not a:
            raise AskError(404, "No such request")
        if a["status"] not in ("pending", "failed"):
            raise AskError(409, "That request has been dealt with")
        return a

    def _send(self, a, who):
        """A failure is kept on the request, so that the owner can try again."""
        try:
            self._request(a, who)
        except DownloadError:
            pass
        return self.db.get_ask(a["id"])

    def _request(self, a, who):
        song = dict(a, album=a["title"] if a["kind"] == "album" else a["album"])
        try:
            res = self.importer.downloader.request(song)
            self.db.set_ask(a["id"], status="sent", note=tidy(res["note"]), decided_by=who)
        except DownloadError as e:
            self.db.set_ask(a["id"], status="failed", note=tidy(e), decided_by=who)
            raise

    def check(self):
        """Mark what has turned up in Plex."""
        arrived = False
        for a in self.db.asks():
            if a["status"] in OPEN and self.find(a["kind"], a["title"], a["artist"]):
                self.db.set_ask(a["id"], status="arrived", note=None)
                log.info("%r, which %s asked for, is in Plex", a["title"], a["member"])
                arrived = True
        if arrived:
            self.changed()
