# Security policy

## Supported versions

Only the latest release gets security fixes. Please update to it and check the problem still happens before you report it.

## Reporting a vulnerability

Please **don't open a public issue** for a security problem.

Report it privately through GitHub instead: open the [Security tab](https://github.com/slinky34/jukebox/security) and click **Report a vulnerability** (or go straight to <https://github.com/slinky34/jukebox/security/advisories/new>). Please include:

- what's affected and what an attacker could do with it
- steps to reproduce, or a proof of concept
- the version you tested, and how you run it (Docker Compose, Portainer, etc.)

Jukebox is maintained by one person as a hobby project. There is no bug bounty and no guaranteed response time, but every report is read and answered as soon as possible. Reporters can be credited in the changelog on request.

## Running it safely

- Keep it on your home network or behind HTTPS (a reverse proxy, Tailscale or similar). Its sign-in is your Plex account, so treat its address like any other Plex login page.
- Your Plex token, Spotify keys and sign-in, Deezer `arl` cookie and Lidarr API key stay on the server, but anyone who can read the config or the data volume can read them, so keep those private.
- Leave `DOWNLOADS=owner` (the default) unless you trust everyone in your playlists.
