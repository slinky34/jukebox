# Changelog

## 0.6.1 - 2026-12-25

- **Explicit or Clean.** Searching for something to request (from The Record Room) now says which is
  which when an album or song comes in both, with the number of songs on an album.
- Exact repeats are listed once.
- Asking for the clean one after the explicit one, or the other way round, is a request of its own.

## 0.6.0 - 2026-12-25

- **Whole Spotify playlists again.** Spotify no longer lists a playlist's songs to an app on its
  own, so imports stopped at 100 songs even with the app details set. The owner can now connect
  Spotify once, under **Import**, and playlists of any length are read in full.
- When only the first 100 songs could be read, the import says why.
- Spotify's own playlists import their first 100 songs again when app details are set.

## 0.5.0 - 2026-12-25

- **Requests on the web page.** What people ask for in The Record Room now shows under
  **Requests**. The owner sees everyone's, with a count of those waiting, and can approve,
  decline or remove them. Everyone else sees their own.
- **Try again** for requests that failed, and for ones deemix or Lidarr accepted but never
  finished, plus **Try all again**.

## 0.4.1 - 2026-12-25

- **Try again** on every song that failed to download, or that still says Downloading, plus
  **Try all again** for the whole playlist. It works for downloads that failed inside deemix,
  which used to ignore a second request for the same song.
- Trying again signs in to deemix afresh, so an expired ARL is reported instead of the
  song staying on Downloading. After changing `DEEMIX_ARL` and updating the
  stack, use **Try all again**.
- On phones, waiting songs show their full title and whether they're downloading or failed.

## 0.4.0 - 2026-12-23

For The Record Room, a music app for Plex on phones, TVs and computers:

- **Apps can sign in.** The app shows or approves a Plex code. Jukebox keeps neither your Plex
  password nor your Plex sign-in, only a hash of the key it gives the app.
- **Requests.** Ask for a song or an album that isn't in Plex. The owner's go straight to deemix
  or Lidarr; everyone else's wait for the owner to approve them. With neither set up, approving
  one means you'll get it yourself. A request is marked as arrived once the music is in Plex.
- **Last.fm.** Plays from the app go to each person's own Last.fm account. Set
  `LASTFM_API_KEY` and `LASTFM_API_SECRET`.
- **Followed playlists.** An imported playlist can keep up with the original: it's read again
  every 6 hours (`FOLLOW_HOURS`). What people change in Jukebox stays.
- Reading Spotify playlists with an app key works again after Spotify renamed an address.

## 0.3.3 - 2026-11-25

- **Find in Plex** on each waiting song: shows the closest tracks in your Plex with how well
  each matches (catching typos, different versions, featured artists and different
  lengths), plus a box to search Plex yourself. **Use this** puts it in the song's place.
- After an update, browsers load the new page straight away instead of an old cached copy.

## 0.3.2 - 2026-11-25

- **Import has its own button.** **Import** next to **+** at the top of the playlist list
  opens the Spotify / Apple Music / Deezer import; it's also on the empty page.

## 0.3.1 - 2026-11-25

- **Edits made in Plex or Plexamp reach everyone faster:** Jukebox now checks every
  10 seconds instead of 20. Set `POLL_SECONDS` to change it (5 is the lowest).

## 0.3.0 - 2026-11-25

- **Import playlists from Spotify, Apple Music and Deezer.** Paste a public playlist link;
  Jukebox finds the songs in your Plex library and makes a shared playlist from them.
  Spotify needs a free app key for playlists over 100 songs.
- **Waiting songs.** Songs not in your Plex yet stay listed under the playlist and are
  added in their place as soon as they appear in Plex (checked every 10 minutes, or
  **Check Plex now**).
- **Download missing songs with deemix or Lidarr.** **Download** / **Download all** on
  waiting songs. Only the server owner by default (`DOWNLOADS=everyone` to let others).
- **Search Deezer** from the song search for things that aren't in Plex, and add or
  download them.
- Security: pasted links are only used to read the playlist from Spotify, Apple Music or
  Deezer themselves; deemix and Lidarr keys stay on the server; only real Deezer track
  links are passed to deemix.

## 0.2.0 - 2026-11-25

- **Clean up 👥 playlists (server owner).** Under **+ > …or clean up 👥 playlists**:
  - **Leftovers:** 👥 playlists still in people's Plex that Jukebox isn't keeping in
    sync, for example one deleted while two copies of Jukebox were running. **Delete**
    removes every copy from everyone's Plex; **Bring back** turns it into a shared
    playlist again. Your own playlists and the shared playlists Jukebox manages are never
    touched.
  - **Shared playlists you're not in**, such as ones rebuilt from other people's copies.
    **Join** to see and edit one, or **Delete** it for everyone.

## 0.1.0 - 2026-11-25

First published release, now as a Docker image: `ghcr.io/slinky34/jukebox`.

- **Runs with docker compose.** Settings go in `.env`; playlists are kept in the
  `jukebox-data` volume, so updating (`docker compose pull && docker compose up -d`)
  never touches them.
- **Brings back shared playlists after a fresh install.** On an empty database Jukebox
  finds the 👥 playlists already in everyone's Plex and rebuilds them with the same songs
  and people, keeping each person's existing copy. The server owner can also run this
  from the web page.
- **Share a playlist you already have** in Plex, by turning it into a shared one or
  sharing a copy.
- **Pick who each playlist is shared with.**
- Security: search, album lookups and cover art now use each person's own Plex access,
  so nobody can see items from libraries you haven't shared with them. Requests from
  other websites are refused, the page sends standard security headers, and Plex tokens
  are kept out of URLs, error messages and logs.
