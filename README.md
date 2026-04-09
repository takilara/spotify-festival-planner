# Spotify Festival Planner

A CLI tool for building Spotify playlists from festival lineups. Give it a list of band names and it finds their top tracks on Spotify — then optionally writes it all back as a playlist on your account.

## Setup

**1. Install dependencies**
```bash
uv sync
```

**2. Create a Spotify app**

Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard), create an app, and add your redirect URI under *Redirect URIs* in the app settings.

**3. Configure credentials**

Copy `.env` and fill in your values:
```
SPOTIFY_CLIENT_ID=your_client_id
SPOTIFY_CLIENT_SECRET=your_client_secret
SPOTIFY_REDIRECT_URI=https://your-redirect-uri/
```

## Usage

### List top songs

No login required. Uses app-level credentials.

```bash
# Comma-separated band names
uv run spotify-festival-planner -b "Amorphis, Insomnium, Dark Tranquillity"

# From a band list file
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt

# Adjust number of songs per band (default: 5)
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt -n 3

# Include a genre summary at the end (useful for spotting wrong matches)
uv run spotify-festival-planner -f bandlists/karmøygeddon-2026-thursday.txt --genres
```

### Manage playlists

Requires a one-time browser login on first use. The token is saved and refreshed automatically.

```bash
# Create a new playlist
uv run spotify-festival-planner playlist create \
  -p "Karmøygeddon 2026 - Thursday" \
  -f bandlists/karmøygeddon-2026-thursday.txt

# Replace all tracks in an existing playlist
uv run spotify-festival-planner playlist update \
  -p "Karmøygeddon 2026 - Thursday" \
  -f bandlists/karmøygeddon-2026-thursday.txt

# List the tracks currently in a playlist (two equivalent forms)
uv run spotify-festival-planner playlist list -p "Karmøygeddon 2026 - Thursday"
uv run spotify-festival-planner playlist      -p "Karmøygeddon 2026 - Thursday"
```

## Band list file format

One entry per line. See [`bandlists/`](bandlists/) for real examples.

```
# Full-line comments are skipped
Dark Tranquillity       # inline comments are stripped before parsing
Wolfheart
Infected Rain

# Quoted names require an exact match — useful for short/common names
"Wheel"

# 22-character Spotify artist IDs bypass search entirely
4msm1QtpV7zMReePhbEQ6H # Wheel
```

**Why use IDs or quotes?**

Spotify's search occasionally returns wrong results for short or uncommon names.
- **Quotes** — force an exact name match; no fuzzy fallback accepted
- **Artist ID** — bypasses search completely; guaranteed to get the right artist

You can find an artist's ID in their Spotify URL:
`https://open.spotify.com/artist/`**`4msm1QtpV7zMReePhbEQ6H`**

## Examples

The [`bandlists/`](bandlists/) directory contains real lineups for Karmøygeddon 2026:

```
bandlists/
├── karmøygeddon-2026-thursday.txt
├── karmøygeddon-2026-friday.txt
└── karmøygeddon-2026-saturday.txt
```

Create playlists for all three days:
```bash
for day in thursday friday saturday; do
  uv run spotify-festival-planner playlist create \
    -p "Karmøygeddon 2026 - ${day^}" \
    -f "bandlists/karmøygeddon-2026-${day}.txt"
done
```

## Options reference

| Option | Short | Description |
|---|---|---|
| `--bands` | `-b` | Comma-separated band names |
| `--file` | `-f` | Text file with one band per line |
| `--songs` | `-n` | Number of top songs per band (default: 5) |
| `--genres` | `-g` | Print a deduplicated genre summary at the end |
| `--market` | | ISO 3166-1 market code for top tracks (default: `US`) |
| `--playlist` | `-p` | Playlist name (required for all `playlist` subcommands) |
| `--public` | | Make a created playlist public (default: private) |
| `--client-id` | | Override `SPOTIFY_CLIENT_ID` from `.env` |
| `--client-secret` | | Override `SPOTIFY_CLIENT_SECRET` from `.env` |
| `--redirect-uri` | | Override `SPOTIFY_REDIRECT_URI` from `.env` |
