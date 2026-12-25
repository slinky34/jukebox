"""The owner's Spotify sign-in, and reading playlists longer than 100 songs.

A stand-in plays Spotify's part, with its rules: an app on its own gets 401 for a playlist's
songs, and the public page stops at 100.
"""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from jukebox import external
from jukebox.app import Hub, create_app
from jukebox.backend import DemoBackend
from jukebox.db import DB
from jukebox.sync import SyncEngine

PID = "3cEYpjA9oz9GiPac4AsH4n"
LINK = f"https://open.spotify.com/playlist/{PID}"


class Reply:
    def __init__(self, data, status=200, headers=None):
        self.data, self.status_code, self.ok = data, status, status < 400
        self.text = data if isinstance(data, str) else json.dumps(data)
        self.headers = {"Content-Type": "text/html; charset=utf-8", **(headers or {})}

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if not self.ok:
            raise external.requests.HTTPError(str(self.status_code))


class FakeSpotify:
    def __init__(self, songs=230):
        self.songs, self.public, self.ended, self.busy, self.editorial, self.refreshed = songs, True, False, 0, False, 0

    def post(self, url, data=None, auth=None, headers=None, **kw):
        kind = data["grant_type"]
        if kind == "client_credentials":
            return Reply({"access_token": "app", "expires_in": 3600})
        if auth != ("ID", "SECRET"):
            return Reply({"error": "invalid_client"}, 400)
        if kind == "refresh_token":
            self.refreshed += 1
            if self.ended or data["refresh_token"] != "R":
                return Reply({"error": "invalid_grant"}, 400)
        elif data["code"] != "good" or data["redirect_uri"] != self.redirect:
            return Reply({"error": "invalid_grant"}, 400)
        return Reply({"access_token": "user", "expires_in": 3600, "refresh_token": "R"})

    def get(self, url, headers=None, **kw):
        u = urlparse(url)
        if u.netloc == "open.spotify.com":
            shown = [{"title": f"Song {i}", "subtitle": "X", "duration": 1} for i in range(min(100, self.songs))]
            ent = {"name": "Long", "trackList": shown}
            page = {"props": {"pageProps": {"state": {"data": {"entity": ent}}}}}
            return Reply(f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(page)}</script>')
        if u.path == "/v1/me":
            return Reply({"display_name": "Sam S"})
        if not u.path.endswith("/items"):
            return Reply({"name": "Long", "public": self.public})
        if headers["Authorization"] != "Bearer user":
            return Reply({"error": {"status": 401, "message": "Valid user authentication required"}}, 401)
        if self.editorial:
            return Reply({}, 404)
        if self.busy:
            self.busy -= 1
            return Reply({"error": {"status": 429}}, 429, {"Retry-After": "1"})
        start = int((parse_qs(u.query).get("offset") or ["0"])[0])
        rows = [{"item": {"type": "track", "name": f"Song {i}", "artists": [{"name": "X"}]}}
                for i in range(start, min(start + 50, self.songs))]
        more = start + 50 < self.songs
        return Reply({"items": rows, "next": f"https://api.spotify.com/v1/playlists/{PID}/items?offset={start + 50}" if more else None})


class SpotifyTest(unittest.TestCase):
    def make(self, **more):
        self.cfg = {"secret": "x" * 64, "client_id": "test", "playlist_prefix": "", "public_url": "",
                    "spotify_client_id": "ID", "spotify_client_secret": "SECRET", **more}
        backend, self.db, hub = DemoBackend(), DB(":memory:"), Hub()
        self.app = create_app(self.cfg, backend, self.db, SyncEngine(self.db, backend, self.cfg, notify=hub.notify), hub)
        self.sp = FakeSpotify()
        self.sp.redirect = self.cfg["spotify_account"].redirect
        external._sp_token.update(value=None, until=0)
        mock.patch.object(external.requests, "get", self.sp.get).start()
        mock.patch.object(external.requests, "post", self.sp.post).start()
        mock.patch.object(external.time, "sleep").start()
        self.addCleanup(mock.patch.stopall)
        self.owner, self.sam = self.client("1"), self.client("2")

    def client(self, member):
        c = TestClient(self.app, base_url=self.cfg["public_url"].rstrip("/") or "http://jukebox.lan:8765", follow_redirects=False)
        c.post("/auth/demo", json={"member": member})
        return c

    def state(self):
        to = self.owner.get("/auth/spotify").headers["location"]
        self.assertTrue(to.startswith("https://accounts.spotify.com/authorize?"))
        q = parse_qs(urlparse(to).query)
        self.assertEqual((q["redirect_uri"], q["client_id"]), ([self.sp.redirect], ["ID"]))
        return q["state"][0]

    def connect(self):
        r = self.owner.post("/api/spotify/finish", json={"url": f"{self.sp.redirect}?code=good&state={self.state()}"})
        self.assertEqual((r.status_code, r.json()["name"]), (200, "Sam S"))

    def read(self):
        return external.fetch_playlist(LINK, self.cfg)

    def test_whole_playlist_once_connected(self):
        self.make()
        got = self.read()
        self.assertEqual(len(got["tracks"]), 100)
        self.assertIn("connect Spotify", got["note"])
        self.connect()
        self.sp.busy = 2  # being asked to slow down isn't the end of it
        got = self.read()
        self.assertEqual([t["title"] for t in got["tracks"]], [f"Song {i}" for i in range(230)])
        self.assertIsNone(got["note"])

    def test_only_the_owner_and_only_their_own_sign_in(self):
        self.make()
        for r in (self.sam.get("/api/spotify"), self.sam.get("/auth/spotify"), self.sam.delete("/api/spotify"),
                  self.sam.post("/api/spotify/finish", json={"url": "x"})):
            self.assertEqual(r.status_code, 403)
        for url in ("", "nonsense", f"{self.sp.redirect}?code=good&state=made-up", f"{self.sp.redirect}?code=good"):
            self.assertEqual(self.owner.post("/api/spotify/finish", json={"url": url}).status_code, 400)
        used = self.state()
        address = {"url": f"{self.sp.redirect}?error=access_denied&state={used}"}
        self.assertEqual(self.owner.post("/api/spotify/finish", json=address).status_code, 400)
        self.assertEqual(self.owner.post("/api/spotify/finish", json={"url": f"{self.sp.redirect}?code=good&state={used}"}).status_code, 400)
        self.assertIsNone(self.db.spotify())
        self.connect()
        self.assertNotIn("R", self.owner.get("/api/spotify").json().values())  # the key itself stays here

    def test_comes_back_by_itself_over_https(self):
        self.make(public_url="https://jukebox.example/")
        s = self.owner.get("/api/spotify").json()
        self.assertEqual((s["redirect"], s["comes_back"]), ("https://jukebox.example/auth/spotify/callback", True))
        elsewhere = TestClient(self.app, base_url="https://jukebox.example", follow_redirects=False)
        r = elsewhere.get(f"/auth/spotify/callback?code=good&state={self.state()}")
        self.assertEqual(r.headers["location"], "/?spotify=1")
        self.assertEqual(self.owner.get("/api/spotify").json()["name"], "Sam S")

    def test_ended_after_six_months(self):
        self.make()
        self.connect()
        self.cfg["spotify_account"]._until = 0
        self.sp.ended = True
        for _ in range(2):
            got = self.read()
            self.assertEqual(len(got["tracks"]), 100)
            self.assertIn("Connect it again", got["note"])
        self.assertEqual(self.sp.refreshed, 1)  # it isn't asked over and over
        self.assertIn("six months", self.owner.get("/api/spotify").json()["error"])
        self.sp.ended = False
        self.connect()
        self.assertEqual(len(self.read()["tracks"]), 230)
        self.owner.delete("/api/spotify")
        self.assertEqual(len(self.read()["tracks"]), 100)

    def test_private_and_spotifys_own(self):
        self.make()
        self.connect()
        self.sp.public = False
        self.assertIn("private", self.read()["note"])
        self.sp.public, self.sp.editorial = True, True
        got = self.read()
        self.assertEqual(len(got["tracks"]), 100)
        self.assertIn("Spotify's own", got["note"])

    def test_no_keys(self):
        self.make(spotify_client_id="", spotify_client_secret="")
        self.assertIn("SPOTIFY_CLIENT_ID", self.read()["note"])
        self.assertFalse(self.owner.get("/api/spotify").json()["ready"])
        self.assertEqual(self.owner.get("/auth/spotify").status_code, 409)


if __name__ == "__main__":
    unittest.main()
