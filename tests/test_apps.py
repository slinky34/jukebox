"""What The Record Room uses: app sign-in, requests, Last.fm and followed playlists (no network)."""
import json
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from jukebox import external, lastfm, plexauth
from jukebox.app import Hub, create_app
from jukebox.backend import DemoBackend
from jukebox.db import DB
from jukebox.downloaders import Downloader, DownloadError, LoginError
from jukebox.importer import Importer
from jukebox.sync import SyncEngine


class FakeDownloader(Downloader):
    name = "fake"

    def __init__(self):
        self.asked, self.fail, self.refused, self.fresh_calls = [], False, False, 0

    def fresh(self):
        self.fresh_calls += 1

    def request(self, song):
        if self.refused:
            self.asked.append(song)
            raise LoginError("ARL expired")
        if self.fail:
            raise DownloadError("Lidarr is off")
        self.asked.append(song)
        return {"note": "Sent"}


class Answer:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.ok = data, status, status == 200

    def json(self):
        return self.data


class AppsTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"secret": "x" * 64, "client_id": "test", "playlist_prefix": "👥 ", "public_url": "", "downloads": "owner",
                    "lastfm_api_key": "K", "lastfm_api_secret": "S"}
        self.backend, self.db = DemoBackend(), DB(":memory:")
        self.backend.demo = False
        self.importer = Importer(self.db, self.backend, self.cfg)
        self.importer.downloader = self.down = FakeDownloader()
        hub = Hub()
        self.app = create_app(self.cfg, self.backend, self.db, SyncEngine(self.db, self.backend, self.cfg, notify=hub.notify), hub, self.importer)
        self.lib = list(self.backend.library.values())
        mock.patch.object(lastfm, "PAUSE", 0).start()
        self.addCleanup(mock.patch.stopall)

    def test_says_which_version(self):
        """Two of the same name are told apart, and one that's there twice is shown once."""
        def album(n, title, explicit, tracks=18):
            return {"id": n, "title": title, "artist": {"name": "2 Chainz"}, "link": f"https://www.deezer.com/album/{n}", "nb_tracks": tracks, "explicit_lyrics": explicit}
        found = Answer({"data": [album(1, "Playaz", True), album(2, "Playaz", False), album(3, "Playaz", True), album(4, "Alone", False), album(5, "Playaz", True, 20)]})
        with mock.patch.object(external, "_get", return_value=found):
            got = external.deezer_albums("playaz")
        self.assertEqual([(a["link"][-1], a["version"], a["tracks"]) for a in got], [("1", "Explicit", 18), ("2", "Clean", 18), ("4", "", 18), ("5", "Explicit", 20)])
        sam = self.sign_in("2")[0]
        ids = [sam.post("/api/requests", json={"kind": "album", "title": "Playaz", "artist": "2 Chainz", "link": a["link"]}).json()["id"] for a in got[:2] + got[:1]]
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(ids[0], ids[2])

    def sign_in(self, member):
        c = TestClient(self.app, base_url="http://jukebox.lan:8765")
        with mock.patch.object(plexauth, "create_pin", return_value={"id": 5, "code": "ABCD"}) as made:
            r = c.post("/api/app/code", json={"device": "Phone"}).json()
        self.assertEqual((r["code"], made.call_args.kwargs), ("ABCD", {"strong": False}))
        with mock.patch.object(plexauth, "check_pin", return_value=None):
            self.assertEqual(c.post(f"/api/app/code/{r['ref']}").json(), {"key": None})
        with mock.patch.object(plexauth, "check_pin", return_value="plex-secret"), \
             mock.patch.object(plexauth, "user_info", return_value={"id": member}):
            got = c.post(f"/api/app/code/{r['ref']}")
            self.assertEqual(c.post(f"/api/app/code/{r['ref']}").status_code, 404)  # once only
        if got.status_code == 200:
            c.headers["Authorization"] = "Bearer " + got.json()["key"]
        return c, got

    def test_sign_in(self):
        c, got = self.sign_in("2")
        self.assertEqual(c.get("/api/me").json()["id"], "2")
        kept = json.dumps(self.db._all("SELECT * FROM app_tokens"))
        self.assertNotIn(got.json()["key"], kept)
        self.assertNotIn("plex-secret", kept)
        self.assertEqual(self.sign_in("999")[1].status_code, 403)
        bad = TestClient(self.app, headers={"Authorization": "Bearer nope"})
        self.assertEqual(bad.get("/api/me").status_code, 401)
        # Someone the server isn't shared with any more is out, key or not.
        left = [m for m in self.backend.members() if m.id != "2"]
        with mock.patch.object(self.backend, "members", return_value=left):
            self.assertEqual(c.get("/api/me").status_code, 401)
        c.delete("/api/app/key")
        self.assertEqual(c.get("/api/me").status_code, 401)

    def test_everything_needs_sign_in(self):
        c = TestClient(self.app)
        for method, path in [("get", "/api/requests"), ("get", "/api/requests/search?q=ab"), ("get", "/api/lastfm"), ("post", "/api/lastfm/connect"),
                             ("delete", "/api/playlists/1/follow"), ("post", "/api/requests/1/approve"), ("delete", "/api/requests/1")]:
            self.assertEqual(getattr(c, method)(path).status_code, 401, path)

    def test_requests_wait_for_the_owner(self):
        (sam, _), (riley, _), (owner, _) = self.sign_in("2"), self.sign_in("3"), self.sign_in("1")
        song = {"kind": "song", "title": "Not Here", "artist": "Nobody", "link": "https://evil.example/", "cover": "http://evil.example/x.jpg"}
        a = sam.post("/api/requests", json=song).json()
        self.assertEqual((a["status"], a["cover"], self.down.asked), ("pending", None, []))
        self.assertIsNone(self.db.get_ask(a["id"])["link"])
        self.assertEqual(sam.post("/api/requests", json=song).json()["id"], a["id"])  # asked twice, kept once
        self.assertEqual(riley.get("/api/requests").json(), [])
        self.assertEqual(riley.delete(f"/api/requests/{a['id']}").status_code, 404)
        self.assertEqual(sam.post(f"/api/requests/{a['id']}/approve").status_code, 403)
        self.down.fail = True
        self.assertEqual(owner.post(f"/api/requests/{a['id']}/approve").json()["status"], "failed")
        self.down.fail = False
        self.assertEqual(owner.post(f"/api/requests/{a['id']}/approve").json()["status"], "sent")
        self.assertEqual(owner.post(f"/api/requests/{a['id']}/decline").status_code, 409)
        self.importer.also[0]()
        self.assertEqual(sam.get("/api/requests").json()[0]["status"], "sent")
        self.backend.library["9"] = {"key": "9", "title": "Not Here", "artist": "Nobody", "album": "X", "duration": 1000}
        self.importer.also[0]()
        self.assertEqual(sam.get("/api/requests").json()[0]["status"], "arrived")

    def test_requests_for_what_is_there_and_from_the_owner(self):
        (sam, _), (owner, _) = self.sign_in("2"), self.sign_in("1")
        t = self.lib[0]
        self.assertEqual(sam.post("/api/requests", json={"kind": "song", "title": t["title"], "artist": t["artist"]}).status_code, 409)
        self.assertEqual(sam.post("/api/requests", json={"kind": "album", "title": t["album"], "artist": t["artist"]}).status_code, 409)
        a = owner.post("/api/requests", json={"kind": "album", "title": "New One", "artist": "Nobody", "link": "https://www.deezer.com/album/12"}).json()
        self.assertEqual(a["status"], "sent")
        self.assertEqual((self.down.asked[0]["album"], self.down.asked[0]["link"]), ("New One", "https://www.deezer.com/album/12"))
        self.importer.downloader = None
        b = sam.post("/api/requests", json={"kind": "song", "title": "By Hand", "artist": "Nobody"}).json()
        self.assertEqual(owner.post(f"/api/requests/{b['id']}/approve").json()["status"], "approved")
        d = sam.post("/api/requests", json={"kind": "song", "title": "No Thanks", "artist": "Nobody"}).json()
        self.assertEqual(owner.post(f"/api/requests/{d['id']}/decline").json()["status"], "declined")
        self.assertEqual(sam.delete(f"/api/requests/{d['id']}").status_code, 200)

    def test_trying_requests_again(self):
        (sam, _), (owner, _) = self.sign_in("2"), self.sign_in("1")
        told = []
        self.importer.also[0].__self__.notify = told.append
        ids = [sam.post("/api/requests", json={"kind": "song", "title": t, "artist": "Nobody"}).json()["id"] for t in ("Stuck", "Failed", "New")]
        self.assertEqual(told, [{"type": "requests"}] * 3)
        status = lambda: [self.db.get_ask(i)["status"] for i in ids]
        self.assertEqual(owner.post(f"/api/requests/{ids[2]}/retry").status_code, 409)  # not approved yet
        self.db.set_ask(ids[0], status="sent")
        self.db.set_ask(ids[1], status="failed")
        for path in (f"{ids[0]}/retry", "retry-all"):
            self.assertEqual(TestClient(self.app).post(f"/api/requests/{path}").status_code, 401)
            self.assertEqual(sam.post(f"/api/requests/{path}").status_code, 403)
        self.assertEqual(owner.post("/api/requests/999/retry").status_code, 404)
        self.assertEqual(owner.post(f"/api/requests/{ids[0]}/retry").json()["status"], "sent")
        self.assertEqual((self.down.fresh_calls, len(self.down.asked)), (1, 1))
        self.down.refused, self.down.asked = True, []
        r = owner.post("/api/requests/retry-all")
        self.assertEqual((r.status_code, r.json()["detail"], len(self.down.asked)), (502, "ARL expired", 1))
        self.down.refused = False
        self.assertEqual(owner.post("/api/requests/retry-all").json(), {"sent": 2, "failed": 0})
        self.assertEqual(status(), ["sent", "sent", "pending"])
        self.importer.downloader = None
        self.assertEqual(owner.post("/api/requests/retry-all").status_code, 409)

    def test_lastfm(self):
        sam, _ = self.sign_in("2")
        sent, answers = [], []

        def post(url, data, **kw):
            sent.append(data)
            return answers.pop(0)
        now = int(time.time())
        play = {"title": "A", "artist": "B", "album": "C", "played_at": now - 60}
        with mock.patch.object(lastfm.requests, "post", side_effect=post):
            self.assertEqual(sam.post("/api/plays", json={"plays": [play]}).json(), {"kept": 0})  # not connected
            answers += [Answer({"token": "T"}), Answer({"error": 14, "message": "Unauthorized Token"}, 403),
                        Answer({"session": {"key": "SK", "name": "sam_fm"}})]
            self.assertEqual(sam.post("/api/lastfm/connect").json()["url"], "https://www.last.fm/api/auth/?api_key=K&token=T")
            self.assertEqual(sam.post("/api/lastfm/finish").json(), {"connected": False})
            self.assertEqual(sam.post("/api/lastfm/finish").json(), {"connected": True})
            self.assertEqual(sent[0]["api_sig"], lastfm.sign({"method": "auth.getToken", "api_key": "K"}, "S"))
            old, future = dict(play, played_at=now - 20 * 86400), dict(play, played_at=now + 9000)
            self.assertEqual(sam.post("/api/plays", json={"plays": [play, play, old, future]}).json(), {"kept": 1})
            service = lastfm.Lastfm(self.db, self.cfg)
            answers.append(Answer({"error": 16, "message": "Try later"}, 503))
            service.send()
            self.assertEqual(self.db.count_plays("2"), 1)  # kept for next time
            answers.append(Answer({"scrobbles": {}}))
            service.send()
            self.assertEqual((sent[-1]["track[0]"], sent[-1]["timestamp[0]"], sent[-1]["sk"]), ("A", str(now - 60), "SK"))
            self.assertEqual(self.db.count_plays("2"), 0)
            sam.post("/api/plays", json={"plays": [dict(play, played_at=now)]})
            answers.append(Answer({"error": 9, "message": "Invalid session key"}, 403))
            service.send()
        status = sam.get("/api/lastfm").json()
        self.assertEqual((status["name"], status["waiting"]), ("sam_fm", 1))
        self.assertIn("ended", status["error"])
        self.assertNotIn("SK", json.dumps(status))
        sam.delete("/api/lastfm")
        self.assertIsNone(sam.get("/api/lastfm").json()["name"])

    def test_following(self):
        sam, _ = self.sign_in("2")
        a, b, c, d = self.lib[0], self.lib[5], self.lib[8], self.lib[11]

        def song(t):
            return {"title": t["title"], "artist": t["artist"], "album": "", "duration": 0, "link": None}
        gone = {"title": "Not In Plex", "artist": "Nobody", "album": "", "duration": 0, "link": None}
        original = {"name": "Mix", "source": "Deezer", "note": None, "tracks": [song(a), gone, song(b)]}
        with mock.patch.object(external, "fetch_playlist", side_effect=lambda *_: json.loads(json.dumps(original))):
            jid = sam.post("/api/import", json={"url": "https://www.deezer.com/playlist/1"}).json()["job"]
            for _ in range(100):
                if sam.get(f"/api/import/{jid}").json()["state"] == "done":
                    break
                time.sleep(.02)
            pid = sam.post(f"/api/import/{jid}/create", json={"follow": True}).json()["id"]
            self.assertEqual(self.db.playlist_keys(pid), [a["key"], b["key"]])
            self.assertEqual(sam.get(f"/api/playlists/{pid}").json()["follow"]["url"], "https://www.deezer.com/playlist/1")
            self.assertEqual(sam.get("/api/playlists").json()[0]["followed"], 1)
            self.assertEqual(sam.post(f"/api/playlists/{pid}/follow/check").status_code, 429)

            def check():
                self.db._run("UPDATE follows SET checked_at=0")
                return sam.post(f"/api/playlists/{pid}/follow/check").json()
            # Someone adds one of their own and takes one out; the original gains one and loses the missing one.
            sam.post(f"/api/playlists/{pid}/tracks", json={"keys": [d["key"]]})
            sam.delete(f"/api/playlists/{pid}/tracks/{b['key']}")
            original["tracks"] = [song(a), song(c), song(b)]
            self.assertEqual(check(), {"added": 1, "waiting": 0, "removed": 1, "error": None})
            self.assertEqual(self.db.playlist_keys(pid), [a["key"], c["key"], d["key"]])
            self.assertEqual(self.db.wanted_for(pid), [])
            original["tracks"] = []  # an empty answer changes nothing
            self.assertIn("empty", check()["error"])
            original.update(tracks=[song(c)], note="Only the first 100")  # nor does a cut-off one take songs out
            self.assertEqual(check()["removed"], 0)
            original.update(tracks=[song(c)], note=None)
            self.assertEqual(check()["removed"], 1)
            self.assertEqual(self.db.playlist_keys(pid), [c["key"], d["key"]])
        self.assertEqual(self.sign_in("3")[0].delete(f"/api/playlists/{pid}/follow").status_code, 404)
        sam.delete(f"/api/playlists/{pid}/follow")
        self.assertIsNone(sam.get(f"/api/playlists/{pid}").json()["follow"])

    def test_spotify_reads_both_shapes(self):
        pages = [{"name": "Mix"}, {"items": [{"item": {"type": "track", "name": "New", "artists": [{"name": "X"}]}},
                                             {"track": {"type": "track", "name": "Old", "artists": [{"name": "Y"}]}}], "next": None}]
        with mock.patch.object(external, "_spotify_get", side_effect=lambda url, token: pages.pop(0)) as got:
            tracks = external._spotify_api("abc", "t")["tracks"]
        self.assertEqual([t["title"] for t in tracks], ["New", "Old"])
        self.assertIn("/playlists/abc/items?", got.call_args.args[0])

    def test_try_again(self):
        owner, sam = [TestClient(self.app, base_url="http://jukebox.lan:8765") for _ in range(2)]
        self.backend.demo = True
        owner.post("/auth/demo", json={"member": "1"})
        sam.post("/auth/demo", json={"member": "2"})
        self.backend.demo = False
        pid = owner.post("/api/playlists", json={"name": "x"}).json()["id"]
        self.db.add_wanted(pid, [{"title": t, "artist": "Nobody"} for t in ("Failed", "Stuck", "New")], "Owner")
        rows = {w["title"]: w["id"] for w in self.db.wanted_for(pid)}
        status = lambda: {w["title"]: w["status"] for w in self.db.wanted_for(pid)}
        self.db.set_wanted(rows["Failed"], status="failed", note="x")
        self.db.set_wanted(rows["Stuck"], status="requested")
        base = f"/api/playlists/{pid}/waiting"
        self.assertEqual(sam.post(f"{base}/retry-all").status_code, 404)
        self.db.add_member(pid, "2", "Owner")
        self.assertEqual(sam.post(f"{base}/retry-all").status_code, 403)
        # An expired ARL stops at the first song and says so.
        self.down.refused = True
        r = owner.post(f"{base}/retry-all")
        self.assertEqual((r.status_code, r.json()["detail"], len(self.down.asked)), (502, "ARL expired", 1))
        self.down.refused, self.down.asked = False, []
        self.assertEqual(owner.post(f"{base}/retry-all").json(), {"sent": 2, "failed": 0})
        self.assertEqual({s["title"] for s in self.down.asked}, {"Failed", "Stuck"})
        self.assertEqual(status(), {"Failed": "requested", "Stuck": "requested", "New": "missing"})
        # One song: a stuck one can be asked for again, with a fresh sign-in.
        before = self.down.fresh_calls
        self.assertEqual(owner.post(f"{base}/{rows['Stuck']}/download").status_code, 200)
        self.assertEqual(self.down.fresh_calls, before + 1)
