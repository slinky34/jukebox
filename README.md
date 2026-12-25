# Jukebox: shared Plex music playlists

Playlists you build together with people on your Plex server. You choose who's in each
playlist, and it's copied into each of their own Plex accounts (shown as `👥 Playlist name`),
so it plays in Plex, Plexamp and any other Plex app. When someone changes it, everyone's
copy updates.

There are two ways to edit:

- **In the Jukebox web page.** Search, add songs or whole albums, drag to reorder, remove.
  Everyone with the page open sees the change straight away, and their Plex copies follow
  within a second or two.
- **In Plex or Plexamp.** Songs added to or removed from your `👥` copy are picked up on the
  next check (every 10 seconds by default) and passed on to everyone. A song added in
  Plex keeps the spot it was added at.

It runs in Docker next to Plex. Your playlists are kept in a Docker volume, so updating
never touches them.

## What you need

- **Docker** on the Plex machine (on Windows: Docker Desktop, with "Start Docker Desktop
  when you sign in" turned on in its settings).
- The **server owner's Plex token** (see below).
- Everyone else just needs a Plex account you already share the server with.

## Set up

1. Make a `jukebox` folder on the Plex machine and put two files from this repository in
   it: [`docker-compose.yml`](docker-compose.yml) and [`.env.example`](.env.example)
   (open each, then **Download raw file**). Or download the whole repository as a zip.
2. Copy `.env.example` to `.env` (exactly that name) and paste your token after `PLEX_TOKEN=`.
3. Open a terminal in the folder (on Windows: right-click the folder > **Open in Terminal**)
   and run:
   ```
   docker compose up -d
   ```
   The first time takes a minute while it downloads.
4. Open `http://<plex-machine-ip>:8765` on any device on your network, and sign in with Plex.

That's it. Docker starts Jukebox again after a reboot or a crash. To see what it's doing:
`docker compose logs -f` (Ctrl+C to stop watching).

If Plex is on a different machine than Docker, set `PLEX_URL` in `.env`, e.g.
`PLEX_URL=http://192.168.1.20:32400`. The other settings in `.env` are explained there.

### Updating

From a terminal in the folder:
```
docker compose pull
docker compose up -d
```
That's all: no files to copy. Your playlists, sharing and sign-in settings stay as they are.
What changed in each version is in [CHANGELOG.md](CHANGELOG.md) and on the
[Releases](https://github.com/slinky34/jukebox/releases) page.

To stay on one version instead of always taking the newest, change `:latest` in
`docker-compose.yml` to a version number, e.g. `ghcr.io/slinky34/jukebox:0.1.0`.

**Don't** run `docker compose down -v` or delete the `jukebox-data` volume: that is where
your playlists live. Plain `docker compose down` is fine.

To back up: `docker compose cp jukebox:/data/jukebox.db jukebox-backup.db`

### With Portainer

1. **Stacks > Add stack**, name it `jukebox`, choose **Web editor**, and paste in
   [`portainer-stack.yml`](portainer-stack.yml). Or choose **Repository** with
   `https://github.com/slinky34/jukebox` and compose path `portainer-stack.yml`.
2. Under **Environment variables**, add `PLEX_TOKEN` with your token. Optional:
   `PLEX_URL` (if Plex isn't on the Docker machine), `JUKEBOX_PORT`, `PUBLIC_URL`,
   `ALLOWED_USERS` (comma-separated).
3. **Deploy the stack**, then open `http://<docker-machine-ip>:8765`.

To update: open the stack and use **Pull and redeploy** (Repository stacks), or
**Update the stack** with **Re-pull image** turned on (Web editor stacks). The
`jukebox-data` volume keeps your playlists. Don't remove it when deleting the stack.

### Moving over from the Windows installer

1. Run `uninstall-windows.bat` first, so the old copy stops. Two copies running at once
   would fight over everyone's playlists, and the old one holds port 8765.
2. Do steps 2 and 3 of "Set up" above.

Your shared playlists come back by themselves: when Jukebox starts with an empty database,
it looks through everyone's Plex for `👥` playlists and turns them back into shared
playlists, with the same songs and the same people, and keeps everyone's existing copies
(no duplicates). The log lists what it found.

What that can't bring back: playlists that had no songs, people who had deleted their copy
from Plex, and who added each song. If you still have the old `data` folder and want those
too, bring the old database in **before** step 3, from a terminal in the jukebox folder:
```
docker compose run --rm --no-deps --user root -v "${PWD}/data:/old" jukebox sh -c "cp /old/* /data/ && chown -R jukebox /data"
```
then `docker compose up -d`.

### Cleaning up 👥 playlists (server owner)

**+** > **…or clean up 👥 playlists** shows:

- **Leftovers**: `👥` playlists in people's Plex that Jukebox isn't keeping in sync, for
  example from a playlist deleted while Jukebox was down or running twice. **Delete**
  removes every copy from everyone's Plex. **Bring back** makes it a shared playlist again.
  If someone's Plex doesn't answer, run Delete again later for their copy.
- **Shared playlists you're not in**, such as ones rebuilt from other people's copies.
  **Join** one to see and edit it, or **Delete** it for everyone.

Shared playlists Jukebox manages, and anyone's own playlists, are never touched by the
leftover clean-up.

### Running it on a different machine than Plex

Jukebox doesn't have to run on the Plex computer. A Proxmox LXC or VM, a NAS, or any
Docker or Portainer host on the same network works. What changes:

- **Set `PLEX_URL` to the Plex computer's address**, e.g. `http://192.168.1.20:32400`.
  The default (`host.docker.internal`) means "this same machine", so it only works when
  Jukebox and Plex share a computer. Give the Plex computer a fixed IP (a DHCP
  reservation in your router) so the address doesn't change under you.
- **Plex has to accept connections from the network.** Check from the new machine:
  `curl http://192.168.1.20:32400/identity` should print a short bit of XML. If it
  doesn't, allow port 32400 in the Plex computer's firewall (the Plex installer usually
  does this). If the curl works but Jukebox says it can't reach Plex or that the token
  was rejected, check Plex's **Settings > Network > Secure connections**: if it's
  **Required**, set it to **Preferred** (the default).
- **The web page moves to the new machine's address**: `http://<new-machine-ip>:8765`.
  Tell everyone the new link; they sign in with Plex once more.
- **Plex sign-in, Plexamp edits and everything else work the same.** Jukebox only talks
  to Plex over the network anyway, and edits made in Plexamp go through Plex.
- **If the Plex computer is off or asleep,** Jukebox keeps running. Changes made in the
  web page meanwhile are saved and reach everyone's Plex once it's back (searching for
  new songs needs Plex, though). At start-up,
  Jukebox waits up to 10 minutes for Plex; Docker restarts it if that runs out.
- **Proxmox LXC:** to run Docker inside an LXC, turn on **Options > Features > Nesting**
  (and **keyctl** for an unprivileged container), then install Docker in it. Or skip
  Docker and run it with Python (see "Without Docker").
- **Only one Jukebox at a time.** Stop the old one before you start the new one, or the
  two will fight over everyone's playlists.

### Moving Jukebox to another machine and keeping your data

You have two choices.

**Quick: let it rebuild.** Stop the old Jukebox, then start the new one with an empty
volume and the right `PLEX_URL`. It finds the `👥` playlists in everyone's Plex and
rebuilds them (see above). You lose only who added each song, playlists with no songs,
and people who had deleted their copy.

**Complete: move the data.** This keeps everything exactly as it was.

1. **On the old machine, stop Jukebox and copy its data out.**
   - Running in Docker (including Docker Desktop on Windows): from a terminal,
     ```
     docker stop jukebox
     docker cp jukebox:/data ./jukebox-data-backup
     ```
     That makes a `jukebox-data-backup` folder holding `jukebox.db` and two small key files.
   - Running with the old Windows installer: run `uninstall-windows.bat`. The data is
     the `data` folder inside the jukebox folder; use that folder below.
2. **Copy that folder to the new machine,** e.g. to `/root/jukebox-data-backup`. Use a USB
   stick, a network share, or from the old machine:
   `scp -r jukebox-data-backup root@<new-machine-ip>:/root/`
3. **On the new machine, load it into a volume before the first start:**
   ```
   docker volume create jukebox-data
   docker run --rm -v jukebox-data:/data -v /root/jukebox-data-backup:/old alpine sh -c "cp -a /old/. /data/ && chown -R 1000:1000 /data"
   ```
4. **Start Jukebox on the new machine**: the Portainer stack or `docker compose up -d`,
   with `PLEX_URL` set to the Plex computer's address. It uses the `jukebox-data` volume
   you just filled. (Docker may say the volume "already exists": that's expected.)
5. **Check it**: the web page shows all your playlists, and the log does *not* say
   "Recovered", which would mean it started empty.
6. **Remove the old one** once you're happy: `docker rm jukebox` on the old machine.
   Leave its volume for a while as a backup; `docker volume rm jukebox-data` deletes it
   for good.

### Finding your Plex token

The easiest way: in Plex Web, open any song, choose **⋯ → Get Info → View XML**. The URL
that opens ends in `X-Plex-Token=xxxxxxxx`. That last part is the token.

Or read it from the server's settings:
- Windows: Registry Editor → `HKEY_CURRENT_USER\Software\Plex, Inc.\Plex Media Server` → `PlexOnlineToken`
- macOS: `defaults read com.plexapp.plexmediaserver PlexOnlineToken`
- Linux: `PlexOnlineToken` in `/var/lib/plexmediaserver/Library/Application Support/Plex Media Server/Preferences.xml`

Keep the token private. It gives full control of your Plex account. It stays in
`.env` (or `config.toml`) on the Plex machine and is never sent to the browser.

## Sharing a playlist you already have

Click **+** next to "Shared playlists", then **…or share one of your Plex playlists**. You'll
see your own music playlists from Plex. Pick one, then choose who it's for.

- **Normally your playlist itself becomes the shared one.** It's renamed with `👥` in
  front, keeps its place in Plex, and from then on it shows everyone's changes. Duplicate
  songs in it are removed, because a shared playlist holds each song once.
- **Tick "Keep my original as well"** if you'd rather leave yours alone. The shared
  playlist is then a separate copy, and later changes to your original don't carry over.
- **Smart playlists** (rule-based ones, like Plexamp's liked tracks) are always shared as
  a copy of the songs in them right now. Rules can't be shared.
- If you later leave or delete the shared playlist, your `👥` copy is removed from Plex.
  That includes one that started out as your own playlist. Tick "Keep my original" if you
  want to be sure you keep it.

Anyone signed in can do this with their own playlists.

## Importing from Spotify, Apple Music or Deezer

Click **Import** (next to **+**), paste a link to a public
playlist, and **Look up**. Jukebox finds each song in your Plex library (allowing for small
differences like "feat. …" or "Remastered") and shows how many it found. Give it a name and
**Create shared playlist**, then pick who it's for.

- **Songs that aren't in your Plex** can be kept as **waiting**. They're listed under the
  playlist and added in their place automatically once they show up in Plex. Jukebox looks
  for them every 10 minutes, or press **Check Plex now**.
- **Missed a match?** Press **Find in Plex** on a waiting song. It lists the closest tracks
  in your Plex with a match percentage (it also looks through the artist's songs), and you
  can search yourself. **Use this** puts the one you pick in the song's place.
- **Spotify** shows only the first 100 songs of a playlist unless someone signs in. To get
  whole playlists:
  1. Create an app at <https://developer.spotify.com/dashboard> and set `SPOTIFY_CLIENT_ID` and
     `SPOTIFY_CLIENT_SECRET`. Spotify asks for a Premium account.
  2. As the owner, open **Import**, then **Spotify: connect it for playlists over 100 songs**.
     Add the Redirect URI shown there to your Spotify app, and press **Connect Spotify**.
  3. Without an https `PUBLIC_URL`, Spotify can't send you back to Jukebox, so you land on a page
     that doesn't load. Paste that page's address into Jukebox.

  Spotify ends the connection every six months, and Jukebox then asks you to connect again.
  Spotify's own editorial playlists ("Today's Top Hits") can't be read by apps at all, so those
  stop at 100, and so do playlists that are set to private.
- **Apple Music** pages show the first 100 songs. **Deezer** gives the whole playlist.
- Only public playlists can be read.

You can also add a song that isn't in Plex while searching: at the bottom of the search
results, **Not in Plex? Search Deezer for it…**. **+** adds it (straight away if it's
actually in Plex, otherwise as waiting); **Get** also downloads it.

## Downloading songs that aren't in Plex

Connect **deemix** or **Lidarr**, and waiting songs get a **Download** button (and
**Download all**). Once the files land in your music library and Plex has scanned them, the
songs are added to the playlist by themselves.

- **deemix** downloads the exact song from Deezer. Set `DEEMIX_URL` (e.g.
  `http://192.168.1.30:6595`) and `DEEMIX_ARL`: your Deezer `arl` cookie (sign in at
  deezer.com, then browser developer tools > Application/Storage > Cookies > `arl`). It needs
  a Deezer account; downloading in lossless needs a paid one.
- **Lidarr** works in albums: it adds the song's whole album (and its artist, without
  following the artist's other albums) and searches your indexers. Set `LIDARR_URL` and
  `LIDARR_API_KEY` (Lidarr > Settings > General). It uses Lidarr's first root folder and
  profiles unless you name others with `LIDARR_ROOT_FOLDER`, `LIDARR_QUALITY_PROFILE`,
  `LIDARR_METADATA_PROFILE`.
- **If downloads stop working,** your `arl` has probably expired. Put a new one in
  `DEEMIX_ARL` and update the stack (a plain restart keeps the old one), then use **Try all again** on
  the playlist. **Try again** does it for one song.
- **Who can download:** `DOWNLOADS=owner` (the default) lets only you; `everyone` lets
  anyone in a playlist; `off` hides it.
- deemix or Lidarr must save into a folder that Plex has as a music library, and Plex needs
  to scan it (turn on **Settings > Library > Scan my library automatically**).
- These keys stay on the server. They never reach the web page.

## The Record Room app

The Record Room plays your Plex music on phones, TVs and computers. In its settings, open
**Jukebox** and type this Jukebox's address. It signs you in with the Plex account the app
already uses. Then you can:

- **Ask for music** that isn't in Plex. The owner's requests go straight to deemix or Lidarr.
  Everyone else's wait until the owner approves them, in the app or under **Requests** on the
  web page. **Try again** there asks for one that failed or never arrived. People see only
  their own.
- **Follow a playlist** on Spotify, Apple Music or Deezer. It's read again every 6 hours: new
  songs are added, and songs taken out of the original are taken out here. Songs you add or
  remove yourself stay that way.
- **Send plays to Last.fm.** The owner first makes a free API account at
  <https://www.last.fm/api/account/create> and sets `LASTFM_API_KEY` and `LASTFM_API_SECRET`.
  Then each person connects their own account. If Plex already sends your plays to Last.fm,
  turn that off, or they count twice.

Away from home the app only connects over https: see [Using it away from home](#using-it-away-from-home).

## Who sees what

**Each playlist has its own list of people.** A new playlist starts with just you, and the
"+ Add people" button under its name lets you pick who else is in it. Only those people:
- see it in the web page
- get a copy in their Plex
- can edit it, including adding or removing people

Click the × on someone's name to remove them. Their copy is deleted from their Plex on the
next sync. You can remove yourself the same way to leave a playlist. A playlist always keeps
at least one person.

**Who can sign in at all:** you (the owner) and anyone you share your Plex server with.
To keep some of those people out of Jukebox entirely, list the ones who *are* allowed in
`ALLOWED_USERS` in `.env`, separated by commas. If you stop sharing the server with someone, they lose
access to Jukebox and their copies stop updating.

Managed Home users (ones without their own Plex login) can be added to playlists and get
copies, but they can't sign in to the web page.

## Good to know

- **Reordering happens in the web page.** Moving songs around inside Plex gets put back on the
  next check. Adds and removes made in Plex do carry over.
- **Deleting your `👥` copy in Plex doesn't leave the playlist.** It's recreated on the next
  check, and the shared playlist isn't affected. Use `ALLOWED_USERS` to leave someone out.
- **Removing a large part of a playlist in one go inside Plex is ignored as a probable glitch.**
  "Large" means more than half the songs, and more than 5. This protects against Plex briefly
  returning an empty list. Do big clear-outs in the web page.
- **Songs from a library a member can't see** are left out of that member's copy only. Their
  chip in the web page shows how many songs they're missing.
- Drag-to-reorder needs a mouse or trackpad. On phones you can add and remove songs, but not
  reorder them.
- Want web-only editing? Set `PULL_FROM_PLEX=false` in `.env`. Changes made inside Plex then get undone.

## Without Docker

Jukebox is a plain Python program too (Python 3.9 or newer). Copy `config.example.toml` to
`config.toml`, fill in `plex_token`, then run `start.bat` (Windows) or `./start.sh`
(macOS/Linux). The first start installs what it needs into `.venv`. Data goes in the `data`
folder next to it: keep that folder when you update. `install-windows.bat` sets it up to
start with Windows.

## Using it away from home

Out of the box, Jukebox can only be reached on your home network. Adding songs from Plexamp
works from anywhere, because that goes through Plex. To open the web page from outside your
network, put it behind something like Tailscale, or a reverse proxy with HTTPS. If you use
a proxy, set `PUBLIC_URL` in `.env` to the outside address.

## Files

- `.env`: your settings (Docker). `config.toml` without Docker. Keep it private: it holds
  your Plex token, and any Spotify, deemix or Lidarr keys.
- In the `jukebox-data` volume (or the `data` folder without Docker):
  - `jukebox.db`: the shared playlists, and the Spotify sign-in if you connected it. Back this
    file up, and keep it private.
  - `session.key`, `client.id`: created automatically.

## Developing

```
python run.py --demo                  # try the UI without Plex (fake server, four pretend users)
docker compose run --rm --no-deps jukebox python run.py --check   # test the Plex connection
pip install httpx && python -m unittest discover tests            # includes web security tests
```

## Disclaimer

This software is provided "as is", without warranty of any kind, as set out in the [license](LICENSE). Use it at your own risk and keep backups of your data.

Jukebox is an independent project and is not affiliated with, endorsed by or sponsored by any of the third-party apps or services it works with. All product names and trademarks are the property of their respective owners.

You are responsible for complying with the terms of service of any service you connect, and with the laws that apply to you. Third-party APIs can change or stop working without notice.

Jukebox doesn't host or supply any music. The optional download feature only passes requests to deemix or Lidarr, which you set up yourself. Only download music you own or are legally allowed to download where you live. Tools like deemix may break Deezer's terms of service and can get your Deezer account suspended. How you use these features is your responsibility.

Parts of this project were written with the help of AI coding tools and reviewed by the maintainer.

## Security

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE). Third-party components and their licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
