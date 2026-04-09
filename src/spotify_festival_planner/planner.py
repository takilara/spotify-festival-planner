"""Core festival planning logic — no CLI or web concerns here."""

from dataclasses import dataclass, field

from .spotify import Artist, SpotifyClient, SpotifyError, Track


@dataclass
class BandEntry:
    name: str           # cleaned name or raw ID
    exact: bool = False # quoted in input → require exact name match
    is_id: bool = False # looks like a Spotify artist ID → fetch directly


@dataclass
class BandResult:
    query: str          # original user input (name or ID)
    artist: Artist | None
    tracks: list[Track] = field(default_factory=list)


def get_tracks_for_bands(
    client: SpotifyClient,
    bands: list[BandEntry],
    num_songs: int = 5,
    market: str = "US",
) -> list[BandResult]:
    """Resolve each band entry to a Spotify artist and return their top tracks."""
    results = []
    for entry in bands:
        if entry.is_id:
            try:
                artist = client.get_artist(entry.name)
            except SpotifyError:
                artist = None
        else:
            artist = client.search_artist(entry.name, exact=entry.exact)

        if artist is None:
            results.append(BandResult(query=entry.name, artist=None))
            continue

        tracks = client.get_top_tracks(artist.id, market=market)[:num_songs]
        results.append(BandResult(query=entry.name, artist=artist, tracks=tracks))
    return results
