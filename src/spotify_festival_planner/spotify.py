"""Spotify Web API client (stateless, reusable by CLI or web layer)."""

import base64
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import urlencode

import httpx

ACCOUNTS_URL = "https://accounts.spotify.com"
API_URL = "https://api.spotify.com/v1"


@dataclass
class Track:
    name: str
    artist: str
    album: str
    popularity: int
    uri: str
    external_url: str


@dataclass
class Artist:
    id: str
    name: str
    genres: list[str]
    popularity: int


class SpotifyError(Exception):
    pass


class SpotifyClient:
    """Spotify API client supporting both Client Credentials and Authorization Code flows."""

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None
        self._http = httpx.Client(timeout=10)

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------

    def authenticate(self) -> None:
        """Fetch and store a Client Credentials access token (app-level, no user)."""
        credentials = self._basic_credentials()
        response = self._http.post(
            f"{ACCOUNTS_URL}/api/token",
            headers={"Authorization": f"Basic {credentials}"},
            data={"grant_type": "client_credentials"},
        )
        self._raise_for_status(response)
        self._token = response.json()["access_token"]

    def authenticate_with_token(self, access_token: str) -> None:
        """Use a pre-obtained user access token directly."""
        self._token = access_token

    def get_auth_url(self, redirect_uri: str, scopes: list[str]) -> str:
        """Return the Spotify authorization URL to open in a browser."""
        params = {
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes),
        }
        return f"{ACCOUNTS_URL}/authorize?{urlencode(params)}"

    def exchange_code(self, code: str, redirect_uri: str) -> tuple[str, str, int]:
        """Exchange an authorization code for access + refresh tokens."""
        response = self._http.post(
            f"{ACCOUNTS_URL}/api/token",
            headers={"Authorization": f"Basic {self._basic_credentials()}"},
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )
        self._raise_for_status(response)
        data = response.json()
        return data["access_token"], data["refresh_token"], data["expires_in"]

    def refresh_access_token(self, refresh_token: str) -> tuple[str, int]:
        """Obtain a new access token using the refresh token."""
        response = self._http.post(
            f"{ACCOUNTS_URL}/api/token",
            headers={"Authorization": f"Basic {self._basic_credentials()}"},
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
        )
        self._raise_for_status(response)
        data = response.json()
        return data["access_token"], data["expires_in"]

    def _basic_credentials(self) -> str:
        return base64.b64encode(
            f"{self._client_id}:{self._client_secret}".encode()
        ).decode()

    # ------------------------------------------------------------------
    # API helpers
    # ------------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        if not self._token:
            raise SpotifyError("Not authenticated. Call authenticate() first.")
        return {"Authorization": f"Bearer {self._token}"}

    def _get(self, path: str, **params) -> dict:
        response = self._http.get(f"{API_URL}{path}", headers=self._headers(), params=params)
        self._raise_for_status(response)
        return response.json()

    def _post(self, path: str, payload: dict) -> dict:
        response = self._http.post(
            f"{API_URL}{path}",
            headers=self._headers() | {"Content-Type": "application/json"},
            json=payload,
        )
        self._raise_for_status(response)
        return response.json()

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_error:
            try:
                detail = response.json().get("error", {})
                msg = detail.get("message", response.text)
            except Exception:
                msg = response.text
            raise SpotifyError(f"Spotify API error {response.status_code}: {msg}")

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def get_artist(self, artist_id: str) -> Artist:
        """Fetch an artist directly by Spotify ID."""
        a = self._get(f"/artists/{artist_id}")
        return Artist(
            id=a["id"],
            name=a["name"],
            genres=a.get("genres", []),
            popularity=a.get("popularity", 0),
        )

    def search_artist(
        self, name: str, min_similarity: float = 0.6, exact: bool = False
    ) -> Artist | None:
        """Return the best-matching artist or None.

        If exact=True (quoted input), only an exact case-insensitive name match
        is accepted — no fuzzy fallback.

        Otherwise, tries a field-filtered search ('artist:name') first, then
        falls back to a plain search, to handle cases where Spotify's field
        filter fails to index an artist correctly.
        """
        query_lower = name.lower()

        def match_score(item: dict) -> float:
            return SequenceMatcher(None, query_lower, item["name"].lower()).ratio()

        def best_from(items: list[dict]) -> dict | None:
            if not items:
                return None
            exact_matches = [a for a in items if a["name"].lower() == query_lower]
            if exact_matches:
                return exact_matches[0]
            if exact:
                return None
            candidate = max(items, key=match_score)
            return candidate if match_score(candidate) >= min_similarity else None

        for query in (f"artist:{name}", name):
            items = self._get("/search", q=query, type="artist", limit=5).get("artists", {}).get("items", [])
            best = best_from(items)
            if best:
                return Artist(
                    id=best["id"],
                    name=best["name"],
                    genres=best.get("genres", []),
                    popularity=best.get("popularity", 0),
                )
            if exact:
                break  # no point trying the plain search for exact-only mode

        return None

    # ------------------------------------------------------------------
    # Tracks
    # ------------------------------------------------------------------

    def get_top_tracks(self, artist_id: str, market: str = "US") -> list[Track]:
        """Return up to 10 top tracks for an artist."""
        data = self._get(f"/artists/{artist_id}/top-tracks", market=market)
        tracks = []
        for t in data.get("tracks", []):
            tracks.append(
                Track(
                    name=t["name"],
                    artist=t["artists"][0]["name"],
                    album=t["album"]["name"],
                    popularity=t.get("popularity", 0),
                    uri=t["uri"],
                    external_url=t["external_urls"].get("spotify", ""),
                )
            )
        return tracks

    # ------------------------------------------------------------------
    # User & playlists (require Authorization Code token)
    # ------------------------------------------------------------------

    def get_current_user(self) -> dict:
        """Return the authenticated user's profile."""
        return self._get("/me")

    def get_user_playlists(self) -> list[dict]:
        """Return all playlists owned by the current user (handles pagination)."""
        playlists: list[dict] = []
        url: str | None = f"{API_URL}/me/playlists?limit=50"
        while url:
            response = self._http.get(url, headers=self._headers())
            self._raise_for_status(response)
            data = response.json()
            playlists.extend(data.get("items", []))
            url = data.get("next")
        return playlists

    def find_playlist_by_name(self, name: str) -> dict | None:
        """Return the first playlist whose name matches (case-insensitive), or None."""
        name_lower = name.lower()
        for pl in self.get_user_playlists():
            if pl and pl.get("name", "").lower() == name_lower:
                return pl
        return None

    def get_playlist_tracks(self, playlist_id: str) -> list[Track]:
        """Return all tracks in a playlist (handles pagination)."""
        tracks: list[Track] = []
        url: str | None = f"{API_URL}/playlists/{playlist_id}/tracks?limit=100"
        while url:
            response = self._http.get(url, headers=self._headers())
            self._raise_for_status(response)
            data = response.json()
            for item in data.get("items", []):
                t = item.get("track")
                if not t or t.get("type") != "track":
                    continue
                tracks.append(Track(
                    name=t["name"],
                    artist=t["artists"][0]["name"],
                    album=t["album"]["name"],
                    popularity=t.get("popularity", 0),
                    uri=t["uri"],
                    external_url=t["external_urls"].get("spotify", ""),
                ))
            url = data.get("next")
        return tracks

    def create_playlist(
        self, user_id: str, name: str, description: str = "", public: bool = False
    ) -> dict:
        """Create a new playlist and return its data."""
        return self._post(
            f"/users/{user_id}/playlists",
            {"name": name, "description": description, "public": public},
        )

    def replace_playlist_tracks(self, playlist_id: str, uris: list[str]) -> None:
        """Replace all tracks in a playlist. First batch uses PUT (clears existing),
        subsequent batches use POST (appends)."""
        first = uris[:100]
        response = self._http.put(
            f"{API_URL}/playlists/{playlist_id}/tracks",
            headers=self._headers() | {"Content-Type": "application/json"},
            json={"uris": first},
        )
        self._raise_for_status(response)
        for i in range(100, len(uris), 100):
            self._post(f"/playlists/{playlist_id}/tracks", {"uris": uris[i : i + 100]})

    def add_tracks(self, playlist_id: str, uris: list[str]) -> None:
        """Append tracks to a playlist, batching in groups of 100."""
        for i in range(0, len(uris), 100):
            self._post(
                f"/playlists/{playlist_id}/tracks",
                {"uris": uris[i : i + 100]},
            )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._http.close()
