# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

A CLI application that generates Spotify playlists from a list of band names.
Intended use case: festival lineup planning (e.g. create a playlist for each day of a festival).
Future state will bring this to a web application.

## Status

Working CLI with full Spotify integration. Core features implemented:

* List top songs per band (Client Credentials auth — no login required)
* Create and update Spotify playlists (Authorization Code flow — requires user login)
* Band input via comma-separated argument or text file (one band per line)
* Smart artist matching with similarity threshold to reject bad matches
* Fallback from `artist:` field search to plain search (fixes indexing gaps like Djerv)
* Exact matching via quoted names, direct lookup via Spotify artist IDs
* Inline `#` comments in band list files
* Genre summary output (`--genres`)
* Persistent OAuth token storage at `~/.cache/spotify-festival-planner/tokens.json`

### Future

* Web app (FastAPI)
* Ability to filter out genres (e.g. exclude "Pop")
* Expected genre hint per band (fuzzy genre matching)
* More control over selected songs (by play count rather than popularity)
* More control over song order (random, by plays, by genre)
* Admin mode: manage named festival lineups, users generate playlists from them

## Commands

```bash
# List top songs for bands (no login required)
uv run spotify-festival-planner -b "Amorphis, Insomnium"
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt

# With genre summary
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt --genres

# Adjust number of songs per band (default 5)
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt -n 3

# Playlist commands (require Spotify login on first run)
uv run spotify-festival-planner playlist create -p "Karmøygeddon 2026 - Thursday" -f bandlists/karmøygeddon-2026-thursday.txt
uv run spotify-festival-planner playlist update -p "Karmøygeddon 2026 - Thursday" -f bandlists/karmøygeddon-2026-thursday.txt
uv run spotify-festival-planner playlist list   -p "Karmøygeddon 2026 - Thursday"

# Shorthand: playlist name only → lists its tracks
uv run spotify-festival-planner playlist -p "Karmøygeddon 2026 - Thursday"

# Override credentials without editing .env
uv run spotify-festival-planner --client-id ID --client-secret SECRET -b "Amorphis"
```

`.env` must contain:
```
SPOTIFY_CLIENT_ID=...
SPOTIFY_CLIENT_SECRET=...
SPOTIFY_REDIRECT_URI=...
```

## Band list file format

One entry per line. Supports:

```
# Full-line comments (skipped entirely)
Amorphis                        # inline comment — ignored
"Wheel"                         # quoted → exact name match only, no fuzzy fallback
4msm1QtpV7zMReePhbEQ6H # Wheel  # 22-char alphanumeric → treated as Spotify artist ID
```

Blank lines are ignored. Inline comments start at the first `#` on the line.

## Architecture

```
src/spotify_festival_planner/
├── spotify.py   # SpotifyClient — pure API layer (auth, search, top tracks, playlists)
├── planner.py   # Core logic — BandEntry → BandResult list
├── auth.py      # OAuth token persistence (~/.cache/spotify-festival-planner/tokens.json)
├── cli.py       # Typer CLI; reads .env / CLI flags, renders Rich tables
└── __init__.py  # Re-exports main()
```

`planner.py`, `auth.py`, and `spotify.py` have no CLI/web imports — they can be reused
directly by a future FastAPI layer.

### Auth flows

| Command group | Flow | Notes |
|---|---|---|
| Root (`-b`/`-f`) | Client Credentials | App-level token, no user login |
| `playlist *` | Authorization Code | User login via browser on first run, token refreshed automatically |

Required scopes for playlist commands: `playlist-modify-public`, `playlist-modify-private`, `playlist-read-private`.

### Artist resolution

`search_artist` in `spotify.py`:
1. Tries `artist:<name>` field search (limit 5 candidates)
2. If no candidate scores ≥ 0.6 similarity, falls back to plain `<name>` search
3. Returns `None` if neither strategy finds a match above threshold
4. `exact=True` (quoted input) skips fuzzy scoring — only accepts a name that matches exactly

`planner.get_tracks_for_bands` checks `BandEntry.is_id` first and calls `get_artist(id)` directly, bypassing search entirely.

## Rules

* Keep `planner.py` and `spotify.py` free of CLI/web concerns
* Add CLI switches to bypass environment variables
* Assume local development in VSCode and CLI initially

## Tooling

* Python 3.14
* `uv` for project management
* FastAPI for any REST APIs if needed
* Always `.gitignore` `.env` files
* `python-dotenv` to read `.env`
