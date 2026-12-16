# Third-party notices

Jukebox is released under the license in [LICENSE](LICENSE). Its Docker image also contains the open-source software below, which keeps its own license. The image is based on the official `python:3.12-slim` (Debian) image, whose packages carry their own licenses.

## Python packages

| Component | License | Project |
|---|---|---|
| FastAPI | MIT | <https://github.com/fastapi/fastapi> |
| Uvicorn | BSD-3-Clause | <https://github.com/encode/uvicorn> |
| PlexAPI | BSD-3-Clause | <https://github.com/pushingkarmaorg/python-plexapi> |
| Requests | Apache-2.0 | <https://github.com/psf/requests> |
| itsdangerous | BSD-3-Clause | <https://github.com/pallets/itsdangerous> |
| tomli | MIT | <https://github.com/hukkin/tomli> |

## Outside services

Playlist links are read from the public Spotify, Apple Music and Deezer web APIs and pages at runtime, under each service's own terms. No data from those services is included in this repository.

Each component is the property of its authors and is distributed under its own license. Full license texts come with each package (in `site-packages`, `node_modules` or the image's `/usr/share/licenses` and `/usr/share/doc` folders) and are available from each project's website. If you notice a missing or wrong entry, please open an issue.
