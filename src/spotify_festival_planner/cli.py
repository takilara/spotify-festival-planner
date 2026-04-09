"""CLI entry point for the Spotify Festival Planner."""

from __future__ import annotations

import os
import re
import time
import webbrowser
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, urlparse

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from .auth import TokenData, clear_tokens, load_tokens, save_tokens
from .planner import BandEntry, get_tracks_for_bands
from .spotify import SpotifyClient, SpotifyError

load_dotenv()

app = typer.Typer(
    help="Festival playlist tool. Pass -b to list top songs; use 'playlist' subcommand to manage playlists.",
    invoke_without_command=True,
)
console = Console()


# Spotify artist IDs are 22-character base-62 strings.
_SPOTIFY_ID_RE = re.compile(r'^[A-Za-z0-9]{22}$')


def _make_entry(token: str) -> BandEntry:
    """Parse a single band token into a BandEntry.

    - Surrounded by double quotes → exact name match only
    - Matches Spotify ID pattern   → fetch by ID directly
    - Otherwise                    → normal fuzzy search
    """
    token = token.strip()
    if token.startswith('"') and token.endswith('"') and len(token) >= 2:
        return BandEntry(name=token[1:-1].strip(), exact=True)
    if _SPOTIFY_ID_RE.match(token):
        return BandEntry(name=token, is_id=True)
    return BandEntry(name=token)


def _parse_bands(bands_str: str) -> list[BandEntry]:
    # Split on commas that are outside quoted strings.
    tokens = re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', bands_str)
    return [_make_entry(t) for t in tokens if t.strip()]


def _read_bands_file(path: Path) -> list[BandEntry]:
    if not path.exists():
        console.print(f"[bold red]Error:[/] File not found: {path}")
        raise typer.Exit(code=1)
    lines = path.read_text().splitlines()
    return [
        _make_entry(line.partition("#")[0])
        for line in lines
        if line.strip() and not line.strip().startswith("#")
    ]


def _resolve_bands(bands: str | None, file: Path | None) -> list[BandEntry]:
    if bands and file:
        console.print("[bold red]Error:[/] Use either --bands or --file, not both.")
        raise typer.Exit(code=1)
    if file:
        return _read_bands_file(file)
    if bands:
        return _parse_bands(bands)
    console.print("[bold red]Error:[/] Provide bands via --bands or --file.")
    raise typer.Exit(code=1)


def _get_credentials(client_id: str | None, client_secret: str | None) -> tuple[str, str]:
    cid = client_id or os.getenv("SPOTIFY_CLIENT_ID", "")
    secret = client_secret or os.getenv("SPOTIFY_CLIENT_SECRET", "")
    if not cid or not secret:
        console.print(
            "[bold red]Error:[/] Spotify credentials missing. "
            "Set SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET in .env "
            "or pass --client-id / --client-secret.",
        )
        raise typer.Exit(code=1)
    return cid, secret


def _print_genre_summary(all_genres: list[str]) -> None:
    unique = sorted(set(all_genres))
    table = Table(title="Genres found", show_lines=False, show_header=False)
    table.add_column("Genre")
    for g in unique:
        table.add_row(g)
    console.print()
    console.print(table)


def _run_songs(
    band_list: list[str],
    num_songs: int,
    market: str,
    client_id: str | None,
    client_secret: str | None,
    show_genres: bool = False,
) -> None:
    cid, secret = _get_credentials(client_id, client_secret)
    try:
        with SpotifyClient(cid, secret) as client:
            client.authenticate()
            results = get_tracks_for_bands(client, band_list, num_songs=num_songs, market=market)
    except SpotifyError as exc:
        console.print(f"[bold red]Spotify error:[/] {exc}")
        raise typer.Exit(code=1)

    all_genres: list[str] = []
    for result in results:
        if result.artist is None:
            console.print(f"\n[yellow]'{result.query}'[/] — artist not found on Spotify.\n")
            continue

        genres = ", ".join(result.artist.genres) if result.artist.genres else "unknown"
        all_genres.extend(result.artist.genres)
        table = Table(
            title=f"{result.artist.name}  [dim]({genres}, popularity {result.artist.popularity})[/dim]",
            show_lines=False,
        )
        table.add_column("#", style="dim", width=3)
        table.add_column("Song", style="bold")
        table.add_column("Album")
        table.add_column("Popularity", justify="right", style="dim")

        for i, track in enumerate(result.tracks, 1):
            table.add_row(str(i), track.name, track.album, str(track.popularity))

        console.print()
        console.print(table)

    if show_genres:
        _print_genre_summary(all_genres)

    console.print()


@app.callback(invoke_without_command=True)
def root(
    ctx: typer.Context,
    bands: Annotated[str | None, typer.Option("--bands", "-b", help="Comma-separated list of band names.")] = None,
    file: Annotated[Path | None, typer.Option("--file", "-f", help="Text file with one band per line.")] = None,
    num_songs: Annotated[int, typer.Option("--songs", "-n", help="Number of top songs per band.")] = 5,
    market: Annotated[str, typer.Option(help="ISO 3166-1 alpha-2 market code.")] = "US",
    show_genres: Annotated[bool, typer.Option("--genres", "-g", help="Print a summary of all genres found.")] = False,
    client_id: Annotated[str | None, typer.Option(help="Spotify client ID (overrides .env).")] = None,
    client_secret: Annotated[str | None, typer.Option(help="Spotify client secret (overrides .env).")] = None,
) -> None:
    """List top songs for the given bands."""
    if ctx.invoked_subcommand is not None:
        return
    if not bands and not file:
        console.print(ctx.get_help())
        raise typer.Exit()
    _run_songs(_resolve_bands(bands, file), num_songs, market, client_id, client_secret, show_genres)


_PLAYLIST_SCOPES = [
    "playlist-modify-public",
    "playlist-modify-private",
    "playlist-read-private",
]

# ---------------------------------------------------------------------------
# Playlist sub-app
# ---------------------------------------------------------------------------

playlist_app = typer.Typer(help="Manage Spotify playlists.", invoke_without_command=True)
app.add_typer(playlist_app, name="playlist")


def _get_redirect_uri(override: str | None) -> str:
    uri = override or os.getenv("SPOTIFY_REDIRECT_URI", "")
    if not uri:
        console.print(
            "[bold red]Error:[/] Redirect URI missing. "
            "Set SPOTIFY_REDIRECT_URI in .env or pass --redirect-uri."
        )
        raise typer.Exit(code=1)
    return uri


def _ensure_user_auth(client: SpotifyClient, redirect_uri: str) -> None:
    """Ensure the client has a valid user-level access token, refreshing or
    running the full browser auth flow as needed."""
    tokens = load_tokens()

    if tokens and not tokens.is_expired():
        client.authenticate_with_token(tokens.access_token)
        return

    if tokens and tokens.is_expired():
        try:
            access_token, expires_in = client.refresh_access_token(tokens.refresh_token)
            save_tokens(TokenData(
                access_token=access_token,
                refresh_token=tokens.refresh_token,
                expires_at=time.time() + expires_in,
            ))
            client.authenticate_with_token(access_token)
            return
        except SpotifyError:
            clear_tokens()

    # Full browser auth flow
    auth_url = client.get_auth_url(redirect_uri, _PLAYLIST_SCOPES)
    console.print("\n[bold]Spotify authorization required.[/]")
    console.print("Opening your browser. If it doesn't open, visit this URL:\n")
    print(f"  {auth_url}\n")
    webbrowser.open(auth_url)
    console.print(
        f"After authorizing, your browser will be redirected to:\n"
    )
    print(f"  {redirect_uri}\n")
    console.print(
        "The page may not load — that's fine.\n"
        "Copy the full URL from your browser's address bar and paste it here.\n"
    )
    redirect_url = console.input("[bold]Paste redirect URL:[/] ").strip()

    parsed = urlparse(redirect_url)
    code = parse_qs(parsed.query).get("code", [None])[0]
    if not code:
        console.print("[bold red]Error:[/] No 'code' parameter found in the URL.")
        raise typer.Exit(code=1)

    access_token, refresh_token, expires_in = client.exchange_code(code, redirect_uri)
    save_tokens(TokenData(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=time.time() + expires_in,
    ))
    client.authenticate_with_token(access_token)
    console.print("[green]Authorized and token saved.[/]\n")


def _resolve_playlist(client: SpotifyClient, name: str) -> dict:
    """Find a user playlist by name or exit with an error, listing available names."""
    all_playlists = client.get_user_playlists()
    for pl in all_playlists:
        if pl and pl.get("name", "").lower() == name.lower():
            return pl
    names = [pl["name"] for pl in all_playlists if pl]
    console.print(f"[bold red]Error:[/] No playlist named '{name}' found in your library.")
    if names:
        console.print("[dim]Available playlists:[/]")
        for n in names:
            console.print(f"  [dim]·[/] {n}")
    raise typer.Exit(code=1)


def _collect_uris(
    client: SpotifyClient,
    band_list: list[str],
    num_songs: int,
    market: str,
    show_genres: bool = False,
) -> list[str]:
    """Resolve bands to tracks, print a summary line per band, return URIs."""
    results = get_tracks_for_bands(client, band_list, num_songs=num_songs, market=market)
    uris: list[str] = []
    all_genres: list[str] = []
    for result in results:
        if result.artist is None:
            console.print(f"[yellow]'{result.query}'[/] — artist not found, skipping.")
            continue
        genres = ", ".join(result.artist.genres) if result.artist.genres else "unknown"
        all_genres.extend(result.artist.genres)
        console.print(f"[green]✓[/] {result.artist.name} ({genres}): {len(result.tracks)} tracks")
        uris.extend(t.uri for t in result.tracks)
    if show_genres:
        _print_genre_summary(all_genres)
    return uris


@playlist_app.callback(invoke_without_command=True)
def playlist_group(
    ctx: typer.Context,
    playlist_name: Annotated[str | None, typer.Option("--playlist", "-p", help="Playlist name.")] = None,
    client_id: Annotated[str | None, typer.Option(help="Spotify client ID (overrides .env).")] = None,
    client_secret: Annotated[str | None, typer.Option(help="Spotify client secret (overrides .env).")] = None,
    redirect_uri: Annotated[str | None, typer.Option(help="OAuth redirect URI (overrides .env).")] = None,
) -> None:
    """Manage Spotify playlists. With only -p, lists tracks in that playlist."""
    if ctx.invoked_subcommand is not None:
        return
    if not playlist_name:
        console.print(ctx.get_help())
        raise typer.Exit()
    # Default: list tracks in the named playlist
    _run_list(playlist_name, client_id, client_secret, redirect_uri)


def _run_list(
    playlist_name: str,
    client_id: str | None,
    client_secret: str | None,
    redirect_uri: str | None,
) -> None:
    cid, secret = _get_credentials(client_id, client_secret)
    ruri = _get_redirect_uri(redirect_uri)
    try:
        with SpotifyClient(cid, secret) as client:
            _ensure_user_auth(client, ruri)
            pl = _resolve_playlist(client, playlist_name)
            tracks = client.get_playlist_tracks(pl["id"])

        table = Table(
            title=f"{pl['name']}  [dim]({len(tracks)} tracks)[/dim]",
            show_lines=False,
        )
        table.add_column("#", style="dim", width=4)
        table.add_column("Song", style="bold")
        table.add_column("Artist")
        table.add_column("Album")

        for i, t in enumerate(tracks, 1):
            table.add_row(str(i), t.name, t.artist, t.album)

        console.print()
        console.print(table)
        console.print()
    except SpotifyError as exc:
        console.print(f"[bold red]Spotify error:[/] {exc}")
        raise typer.Exit(code=1)


@playlist_app.command("list")
def list_playlist(
    playlist_name: Annotated[str, typer.Option("--playlist", "-p", help="Playlist name.")],
    client_id: Annotated[str | None, typer.Option(help="Spotify client ID (overrides .env).")] = None,
    client_secret: Annotated[str | None, typer.Option(help="Spotify client secret (overrides .env).")] = None,
    redirect_uri: Annotated[str | None, typer.Option(help="OAuth redirect URI (overrides .env).")] = None,
) -> None:
    """List tracks in a playlist."""
    _run_list(playlist_name, client_id, client_secret, redirect_uri)


@playlist_app.command("create")
def create_playlist(
    playlist_name: Annotated[str, typer.Option("--playlist", "-p", help="Name of the new playlist.")],
    bands: Annotated[str | None, typer.Option("--bands", "-b", help="Comma-separated list of band names.")] = None,
    file: Annotated[Path | None, typer.Option("--file", "-f", help="Text file with one band per line.")] = None,
    num_songs: Annotated[int, typer.Option("--songs", "-n", help="Number of top songs per band.")] = 5,
    market: Annotated[str, typer.Option(help="ISO 3166-1 alpha-2 market code.")] = "US",
    public: Annotated[bool, typer.Option(help="Make the playlist public.")] = False,
    show_genres: Annotated[bool, typer.Option("--genres", "-g", help="Print a summary of all genres found.")] = False,
    client_id: Annotated[str | None, typer.Option(help="Spotify client ID (overrides .env).")] = None,
    client_secret: Annotated[str | None, typer.Option(help="Spotify client secret (overrides .env).")] = None,
    redirect_uri: Annotated[str | None, typer.Option(help="OAuth redirect URI (overrides .env).")] = None,
) -> None:
    """Create a new Spotify playlist from a list of bands."""
    cid, secret = _get_credentials(client_id, client_secret)
    ruri = _get_redirect_uri(redirect_uri)
    band_list = _resolve_bands(bands, file)

    try:
        with SpotifyClient(cid, secret) as client:
            _ensure_user_auth(client, ruri)
            uris = _collect_uris(client, band_list, num_songs, market, show_genres)
            if not uris:
                console.print("[bold red]No tracks found.[/]")
                raise typer.Exit(code=1)

            user = client.get_current_user()
            pl = client.create_playlist(user["id"], playlist_name, public=public)
            client.add_tracks(pl["id"], uris)

            url = pl["external_urls"].get("spotify", "")
            console.print(f"\n[bold green]Playlist created:[/] {playlist_name}")
            console.print(f"[dim]{url}[/]")
            console.print(f"{len(uris)} tracks · {len(band_list)} bands queried")
    except SpotifyError as exc:
        console.print(f"[bold red]Spotify error:[/] {exc}")
        raise typer.Exit(code=1)


@playlist_app.command("update")
def update_playlist(
    playlist_name: Annotated[str, typer.Option("--playlist", "-p", help="Name of the playlist to update.")],
    bands: Annotated[str | None, typer.Option("--bands", "-b", help="Comma-separated list of band names.")] = None,
    file: Annotated[Path | None, typer.Option("--file", "-f", help="Text file with one band per line.")] = None,
    num_songs: Annotated[int, typer.Option("--songs", "-n", help="Number of top songs per band.")] = 5,
    market: Annotated[str, typer.Option(help="ISO 3166-1 alpha-2 market code.")] = "US",
    show_genres: Annotated[bool, typer.Option("--genres", "-g", help="Print a summary of all genres found.")] = False,
    client_id: Annotated[str | None, typer.Option(help="Spotify client ID (overrides .env).")] = None,
    client_secret: Annotated[str | None, typer.Option(help="Spotify client secret (overrides .env).")] = None,
    redirect_uri: Annotated[str | None, typer.Option(help="OAuth redirect URI (overrides .env).")] = None,
) -> None:
    """Replace all tracks in an existing playlist with songs from a new band list."""
    cid, secret = _get_credentials(client_id, client_secret)
    ruri = _get_redirect_uri(redirect_uri)
    band_list = _resolve_bands(bands, file)

    try:
        with SpotifyClient(cid, secret) as client:
            _ensure_user_auth(client, ruri)
            pl = _resolve_playlist(client, playlist_name)
            uris = _collect_uris(client, band_list, num_songs, market, show_genres)
            if not uris:
                console.print("[bold red]No tracks found.[/]")
                raise typer.Exit(code=1)

            client.replace_playlist_tracks(pl["id"], uris)
            console.print(f"\n[bold green]Playlist updated:[/] {playlist_name}")
            console.print(f"{len(uris)} tracks · {len(band_list)} bands queried")
    except SpotifyError as exc:
        console.print(f"[bold red]Spotify error:[/] {exc}")
        raise typer.Exit(code=1)


def main() -> None:
    app()
