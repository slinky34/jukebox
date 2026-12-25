"""The owner's Spotify sign-in, which reading a whole playlist needs.

Since 2026 Spotify refuses to list a playlist's songs to an app on its own (401 "Valid user
authentication required"), even a public one. Someone has to sign in to Spotify once. That
lasts six months, and then Spotify wants it done again.

Spotify only sends people back to an https address or to 127.0.0.1. Without an https
PUBLIC_URL the browser therefore ends up on a page that doesn't load, and the owner pastes
that page's address into Jukebox instead.
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests

log = logging.getLogger("jukebox.spotify")
TOKEN_URL = "https://accounts.spotify.com/api/token"
TIMEOUT = 20
STATE_LASTS = 900
AGAIN = "Spotify has ended the connection, which it does every six months. Connect it again under Import."
BAD_KEYS = "Spotify didn't accept SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET."


class SpotifyError(Exception):
    """Something the owner should be told."""


class Spotify:
    def __init__(self, db, cfg):
        self.db = db
        self.cid = (cfg.get("spotify_client_id") or "").strip()
        self.secret = (cfg.get("spotify_client_secret") or "").strip()
        public = (cfg.get("public_url") or "").strip().rstrip("/")
        self.comes_back = public.lower().startswith("https://")
        base = public if self.comes_back else f"http://127.0.0.1:{cfg.get('port') or 8765}"
        self.redirect = base + "/auth/spotify/callback"
        self.problem = None
        self._states, self._lock = {}, threading.Lock()
        self._access, self._until = None, 0

    @property
    def ready(self):
        return bool(self.cid and self.secret)

    def status(self):
        row = self.db.spotify()
        return {"ready": self.ready, "name": row["name"] if row else None, "redirect": self.redirect,
                "comes_back": self.comes_back, "error": self.problem or (row["error"] if row else None)}

    # ---- connecting -------------------------------------------------------------

    def begin(self):
        """Spotify's page where the owner says yes."""
        if not self.ready:
            raise SpotifyError("Set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET first")
        now, state = time.time(), secrets.token_urlsafe(24)
        with self._lock:
            self._states = {k: v for k, v in self._states.items() if v > now}
            self._states[state] = now + STATE_LASTS
        self.problem = None
        # Listing any playlist's songs needs this permission. Private playlists are still left alone.
        return "https://accounts.spotify.com/authorize?" + urlencode({
            "client_id": self.cid, "response_type": "code", "redirect_uri": self.redirect,
            "state": state, "scope": "playlist-read-private"})

    def finish_from(self, address):
        """`address` is where the browser ended up, pasted in."""
        q = parse_qs(urlparse((address or "").strip()).query)
        self.finish(*((q.get(k) or [""])[0] for k in ("code", "state", "error")))

    def finish(self, code, state, error=""):
        try:
            self._finish(code, state, error)
            self.problem = None
        except SpotifyError as e:
            self.problem = str(e)
            raise

    def _finish(self, code, state, error):
        with self._lock:
            good = self._states.pop(state, 0) > time.time()
        if not good:
            raise SpotifyError("That isn't the address from this sign-in, or it took too long. Press Connect Spotify again.")
        if error or not code:
            raise SpotifyError("Spotify sign-in wasn't completed. Press Connect Spotify again.")
        got = self._ask({"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect})
        try:
            me = requests.get("https://api.spotify.com/v1/me", timeout=TIMEOUT,
                              headers={"Authorization": f"Bearer {got['access_token']}"})
        except requests.RequestException as e:
            raise SpotifyError(f"Couldn't reach Spotify ({type(e).__name__})")
        if me.status_code == 403:
            raise SpotifyError("Spotify refused this account. The Spotify app's owner needs Premium, and any other "
                               "account has to be added to the app under User Management.")
        name = (me.json().get("display_name") if me.ok else None) or "Spotify"
        with self._lock:
            self.db.set_spotify(got["refresh_token"], name)
            self._keep(got)
        log.info("Spotify is connected as %s", name)

    def disconnect(self):
        with self._lock:
            self.db.delete_spotify()
            self._access, self._until, self.problem = None, 0, None

    # ---- using it ---------------------------------------------------------------

    def token(self):
        """A token for reading playlists, or None if nobody has connected Spotify."""
        with self._lock:
            row = self.db.spotify()
            if not row or not self.ready:
                return None
            if row["error"]:
                raise SpotifyError(row["error"])
            if not self._access or time.time() > self._until - 60:
                got = self._ask({"grant_type": "refresh_token", "refresh_token": row["refresh"]})
                self._keep(got)
                if got.get("refresh_token"):  # sometimes it hands out a new one
                    self.db.set_spotify(got["refresh_token"], row["name"])
            return self._access

    def _keep(self, got):
        self._access, self._until = got["access_token"], time.time() + int(got.get("expires_in") or 3600)

    def _ask(self, form):
        try:
            r = requests.post(TOKEN_URL, data=form, auth=(self.cid, self.secret), timeout=TIMEOUT)
            data = r.json()
        except (requests.RequestException, ValueError) as e:
            raise SpotifyError(f"Couldn't reach Spotify ({type(e).__name__})")
        if r.ok and data.get("access_token"):
            return data
        why = data.get("error")
        if why == "invalid_client":
            raise SpotifyError(BAD_KEYS)
        if why == "invalid_grant" and form["grant_type"] == "refresh_token":
            self.db.set_spotify_error(AGAIN)
            raise SpotifyError(AGAIN)
        raise SpotifyError(f"Spotify didn't finish the sign-in ({why or r.status_code}). Press Connect Spotify again.")
