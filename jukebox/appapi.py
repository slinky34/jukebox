"""What The Record Room (the phone, TV and computer apps) uses: signing in, asking for music,
Last.fm, and keeping a playlist up with the original.

An app signs in with a Plex code made here, which the person says yes to with their own Plex
account. Their Plex sign-in is only used to see who they are, and isn't kept. The app gets a
key of its own, and only a hash of that is stored.
"""
from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import time
from typing import List, Literal, Optional

import requests
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import __version__, plexauth
from .asks import AskError
from .lastfm import LastfmError

log = logging.getLogger("jukebox.apps")
CODE_LASTS = 900
MOST_CODES = 100  # waiting at once, from everyone


def hashed(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def app_key(request: Request) -> Optional[str]:
    kind, _, key = (request.headers.get("authorization") or "").partition(" ")
    return key.strip() if kind.lower() == "bearer" and key.strip() else None


class DeviceIn(BaseModel):
    device: str = Field("", max_length=100)


class AskIn(BaseModel):
    kind: Literal["song", "album"]
    title: str = Field(min_length=1, max_length=300)
    artist: str = Field("", max_length=300)
    album: str = Field("", max_length=300)
    duration: int = Field(0, ge=0, le=86_400_000)
    link: Optional[str] = None
    cover: Optional[str] = None


class PlayIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    artist: str = Field(min_length=1, max_length=500)
    album: str = Field("", max_length=500)
    duration: int = Field(0, ge=0, le=86_400_000)
    played_at: float = 0


class PlaysIn(BaseModel):
    plays: List[PlayIn] = Field(max_length=500)


def add_app_routes(app, cfg, backend, db, user, member_map, get_or_404, changed, asks, lastfm, follower):
    codes, lock = {}, threading.Lock()

    def member(u):
        return member_map()[u["id"]]

    def owner(u=Depends(user)):
        m = member(u)
        if not m.is_owner:
            raise HTTPException(403, "Only the server's owner can do that")
        return m

    # ---- signing in ---------------------------------------------------------------

    @app.get("/api/app")
    def about():
        """Lets an app check that this address is a Jukebox."""
        return {"jukebox": __version__, "demo": backend.demo}

    @app.post("/api/app/code")
    def make_code(body: DeviceIn):
        now = time.time()
        with lock:
            for k in [k for k, v in codes.items() if v["until"] < now]:
                del codes[k]
            if len(codes) >= MOST_CODES:
                raise HTTPException(429, "Too many people are signing in. Try again in a few minutes.")
        try:
            pin = {"id": 0, "code": "DEMO"} if backend.demo else plexauth.create_pin(cfg["client_id"], strong=False)
        except requests.RequestException:
            raise HTTPException(502, "Jukebox couldn't reach Plex")
        ref = secrets.token_urlsafe(24)
        with lock:
            codes[ref] = {**pin, "until": now + CODE_LASTS, "device": body.device}
        return {"ref": ref, "code": pin["code"]}

    @app.post("/api/app/code/{ref}")
    def use_code(ref: str):
        """`key` is null until the code has been said yes to."""
        with lock:
            c = codes.get(ref)
        if not c or c["until"] < time.time():
            raise HTTPException(404, "That code ran out. Try again.")
        if backend.demo:
            m = backend.members()[0]
        else:
            try:
                token = plexauth.check_pin(cfg["client_id"], c["id"], c["code"], tries=1)
                if not token:
                    return {"key": None}
                who = str(plexauth.user_info(cfg["client_id"], token)["id"])
            except requests.RequestException:
                raise HTTPException(502, "Jukebox couldn't reach Plex")
            m = {m.id: m for m in backend.members(refresh=True)}.get(who)
        with lock:
            if codes.pop(ref, None) is None:
                raise HTTPException(404, "That code ran out. Try again.")
        if not m:
            raise HTTPException(403, "Your Plex account doesn't have access to this server")
        key = secrets.token_urlsafe(32)
        db.add_app(hashed(key), m.id, c["device"])
        log.info("%s signed in on %s", m.title, c["device"] or "an app")
        return {"key": key}

    @app.delete("/api/app/key")
    def sign_out(request: Request, u=Depends(user)):
        if key := app_key(request):
            db.delete_app(hashed(key))
        return {"ok": True}

    # ---- asking for music --------------------------------------------------------------

    def answered(fn, *args):
        try:
            return asks.public(fn(*args))
        except AskError as e:
            raise HTTPException(e.status, str(e))

    @app.get("/api/requests/search")
    def search_outside(q: str = "", u=Depends(user)):
        q = q.strip()
        if len(q) < 2:
            return {"songs": [], "albums": []}
        try:
            return asks.search(q)
        except Exception as e:
            log.warning("Deezer search failed: %s", e)
            raise HTTPException(502, "Couldn't search Deezer right now")

    @app.get("/api/requests")
    def list_asks(u=Depends(user)):
        return asks.list(member(u))

    @app.post("/api/requests")
    def add_ask(body: AskIn, u=Depends(user)):
        song = body.model_dump(exclude={"kind"})
        song.update({k: song[k].strip() for k in ("title", "artist", "album")})
        if not song["title"]:
            raise HTTPException(400, "Nothing was asked for")
        if not re.fullmatch(rf"https://www\.deezer\.com/(?:[a-z]{{2}}/)?{'track' if body.kind == 'song' else 'album'}/\d{{1,20}}", song["link"] or ""):
            song["link"] = None
        if not re.fullmatch(r"https://[\w.-]+\.dzcdn\.net/[\w./-]{1,300}", song["cover"] or ""):
            song["cover"] = None
        return answered(asks.add, member(u), body.kind, song)

    @app.post("/api/requests/{aid}/approve")
    def approve(aid: int, m=Depends(owner)):
        return answered(asks.approve, aid, m)

    @app.post("/api/requests/{aid}/decline")
    def decline(aid: int, m=Depends(owner)):
        return answered(asks.decline, aid, m)

    @app.post("/api/requests/{aid}/retry")
    def retry(aid: int, m=Depends(owner)):
        return answered(asks.retry, aid, m)

    @app.post("/api/requests/retry-all")
    def retry_requests(m=Depends(owner)):
        try:
            return asks.retry_all(m)
        except AskError as e:
            raise HTTPException(e.status, str(e))

    @app.delete("/api/requests/{aid}")
    def forget(aid: int, u=Depends(user)):
        a = db.get_ask(aid)
        if not a or (a["member_id"] != u["id"] and not member(u).is_owner):
            raise HTTPException(404, "No such request")
        db.delete_ask(aid)
        asks.changed()
        return {"ok": True}

    # ---- Last.fm -------------------------------------------------------------------------

    def told(fn, *args):
        if not lastfm.ready:
            raise HTTPException(409, "Last.fm isn't set up on this Jukebox")
        try:
            return fn(*args)
        except LastfmError as e:
            raise HTTPException(502, str(e))

    @app.get("/api/lastfm")
    def lastfm_status(u=Depends(user)):
        return lastfm.status(u["id"])

    @app.post("/api/lastfm/connect")
    def lastfm_connect(u=Depends(user)):
        return {"url": told(lastfm.begin, u["id"])}

    @app.post("/api/lastfm/finish")
    def lastfm_finish(u=Depends(user)):
        return {"connected": told(lastfm.finish, u["id"])}

    @app.delete("/api/lastfm")
    def lastfm_disconnect(u=Depends(user)):
        db.delete_lastfm(u["id"])
        return {"ok": True}

    @app.post("/api/plays")
    def plays(body: PlaysIn, u=Depends(user)):
        return {"kept": lastfm.heard(u["id"], [p.model_dump() for p in body.plays])}

    @app.post("/api/now-playing")
    def now_playing(body: PlayIn, u=Depends(user)):
        lastfm.now_playing(u["id"], body.model_dump())
        return {"ok": True}

    # ---- followed playlists ------------------------------------------------------------------

    @app.post("/api/playlists/{pid}/follow/check")
    def follow_check(pid: int, u=Depends(user)):
        get_or_404(pid, u)
        f = db.follow(pid)
        if not f:
            raise HTTPException(404, "That playlist isn't following another one")
        if time.time() - f["checked_at"] < 30:
            raise HTTPException(429, "It was checked a moment ago")
        added, waiting, removed = follower.refresh(f)
        return {"added": added, "waiting": waiting, "removed": removed, "error": db.follow(pid)["error"]}

    @app.delete("/api/playlists/{pid}/follow")
    def unfollow(pid: int, u=Depends(user)):
        get_or_404(pid, u)
        if db.follow(pid):
            db.delete_follow(pid)
            changed(pid, u["title"], "stopped following the original")
        return {"ok": True}
