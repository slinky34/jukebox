"""Sending what people play in The Record Room to their own Last.fm accounts.

The owner gets a free API key from Last.fm. Everyone then connects an account of their own.
Plays wait in the database until Last.fm has them, so being offline loses nothing (Last.fm
takes plays up to two weeks old).
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from urllib.parse import urlencode

import requests

from . import __version__

log = logging.getLogger("jukebox.lastfm")
API = "https://ws.audioscrobbler.com/2.0/"
OLDEST = 13 * 86400
AT_ONCE = 50  # Last.fm's limit for one request
PAUSE = 0.6   # it asks for only a few requests a second, everyone here together
NOT_YET, EXPIRED, ENDED = 14, (4, 15), 9


class LastfmError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def sign(params, secret):
    return hashlib.md5(("".join(k + params[k] for k in sorted(params)) + secret).encode()).hexdigest()


class Lastfm:
    def __init__(self, db, cfg):
        self.db = db
        self.key, self.secret = (cfg.get("lastfm_api_key") or "").strip(), (cfg.get("lastfm_api_secret") or "").strip()
        self.tokens = {}  # member id -> a token waiting for their yes
        self._turn, self._wake, self._stop = threading.Lock(), threading.Event(), threading.Event()

    @property
    def ready(self):
        return bool(self.key and self.secret)

    def call(self, method, **params):
        form = {"method": method, "api_key": self.key, **params}
        form.update(api_sig=sign(form, self.secret), format="json")
        with self._turn:
            try:
                r = requests.post(API, data=form, timeout=25, headers={"User-Agent": f"Jukebox/{__version__}"})
            except requests.RequestException as e:
                raise LastfmError(0, f"Couldn't reach Last.fm ({type(e).__name__})")
            finally:
                time.sleep(PAUSE)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if not r.ok or "error" in data:
            raise LastfmError(int(data.get("error") or 0), str(data.get("message") or f"Last.fm answered with an error ({r.status_code})"))
        return data

    # ---- connecting -------------------------------------------------------------

    def status(self, member_id):
        row = self.db.lastfm(member_id)
        return {"available": self.ready, "name": row["name"] if row else None, "error": row["error"] if row else None,
                "waiting": self.db.count_plays(member_id) if row else 0}

    def begin(self, member_id):
        """The page where they say yes. `finish` is asked until they have."""
        token = self.call("auth.getToken")["token"]
        self.tokens[member_id] = token
        return "https://www.last.fm/api/auth/?" + urlencode({"api_key": self.key, "token": token})

    def finish(self, member_id):
        """True once they've said yes, False while they haven't."""
        token = self.tokens.get(member_id)
        if not token:
            raise LastfmError(0, "Start again: that took too long")
        try:
            got = self.call("auth.getSession", token=token)["session"]
        except LastfmError as e:
            if e.code == NOT_YET:
                return False
            if e.code in EXPIRED:
                self.tokens.pop(member_id, None)
                raise LastfmError(e.code, "Start again: that took too long")
            raise
        self.tokens.pop(member_id, None)
        self.db.set_lastfm(member_id, got["key"], got["name"])
        self._wake.set()
        return True

    # ---- plays --------------------------------------------------------------------

    def heard(self, member_id, plays):
        if not self.db.lastfm(member_id):
            return 0
        now = time.time()
        n = self.db.add_plays(member_id, [p for p in plays if now - OLDEST < p["played_at"] < now + 300])
        self._wake.set()
        return n

    def now_playing(self, member_id, p):
        """Shows on their profile. Not worth an error when it fails."""
        row = self.db.lastfm(member_id)
        if not self.ready or not row or row["error"]:
            return
        try:
            self.call("track.updateNowPlaying", sk=row["key"], **self._song(p),
                      **({"duration": str(p["duration"] // 1000)} if p.get("duration") else {}))
        except LastfmError as e:
            log.info("Last.fm didn't take what's playing: %s", e)

    @staticmethod
    def _song(p):
        return {"artist": p["artist"], "track": p["title"], **({"album": p["album"]} if p.get("album") else {})}

    def send(self):
        self.db.drop_plays_before(time.time() - OLDEST)
        if not self.ready:
            return
        for row in self.db.lastfm_accounts():
            while not self._stop.is_set():
                plays = self.db.plays(row["member_id"], AT_ONCE)
                if not plays:
                    break
                form = {f"{k}[{i}]": v for i, p in enumerate(plays)
                        for k, v in {**self._song(p), "timestamp": str(int(p["played_at"]))}.items()}
                try:
                    self.call("track.scrobble", sk=row["key"], **form)
                except LastfmError as e:
                    log.info("Last.fm didn't take plays: %s", e)
                    if e.code == ENDED:  # they took the access away on Last.fm
                        self.db.set_lastfm_error(row["member_id"], "Last.fm has ended the connection. Connect it again.")
                    break
                # It has seen them all. The few it ignores wouldn't go in later either.
                self.db.delete_plays([p["id"] for p in plays])

    def start(self):
        threading.Thread(target=self._loop, name="lastfm", daemon=True).start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def _loop(self):
        while not self._stop.is_set():
            self._wake.wait(600)
            self._wake.clear()
            if self._stop.is_set():
                break
            try:
                self.send()
            except Exception:
                log.exception("Sending plays to Last.fm failed; trying again later")
