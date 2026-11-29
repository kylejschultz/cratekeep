"""Smoke-only WSGI harness with deterministic server-side CAA bytes.

The injection is a Python config callback supplied directly to ``create_app``.
Production startup has no environment, HTTP, or persisted-data switch that can
activate it, so the seam cannot turn provider URLs into an SSRF path.
"""

from __future__ import annotations

import base64
import threading
import time

from beets_mvp import create_app as create_cratekeep_app
from beets_mvp.musicbrainz import ProviderError


ARTWORK_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/"
    "2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAMAAwDASIAAhEBAxEB/"
    "8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2Jy"
    "ggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLD"
    "xMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3"
    "AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6"
    "goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD53ooo"
    "r9APzI//2Q=="
)

EXISTING_ARTWORK_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMDAsKCwsNDhIQDQ4RDgsLEBYQERMUFRUVDA8XGBYUGBIUFRT/"
    "2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAAMAAwDASIAAhEBAxEB/"
    "8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2Jy"
    "ggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLD"
    "xMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3"
    "AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6"
    "goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD5Xooo"
    "rwj+kD//2Q=="
)

PROVIDER_CALLS: dict[str, int] = {}
PROVIDER_LOCK = threading.Lock()


def deterministic_artwork_fetcher(candidate: dict) -> bytes:
    artwork = candidate.get("artwork")
    assert isinstance(artwork, dict) and artwork.get("source") == "cover-art-archive"
    return ARTWORK_JPEG


def deterministic_musicbrainz_provider(query: dict, *, limit: int) -> list[dict]:
    """Resolve exact release IDs without external traffic for browser smoke tests."""
    with PROVIDER_LOCK:
        album_key = str(query.get("album") or "")
        PROVIDER_CALLS[album_key] = PROVIDER_CALLS.get(album_key, 0) + 1
    if album_key == "Inbox Ready" and PROVIDER_CALLS[album_key] == 1:
        raise ProviderError("Fixture MusicBrainz cooldown", retryable=True, code="provider_cooldown", retry_after_seconds=1)
    release_id = query.get("musicbrainz_id")
    release_group_id = query.get("musicbrainz_release_group_id")
    if release_group_id:
        assert limit == 10
        return [{
            "provider_id": f"123e4567-e89b-42d3-a456-42661417402{index}",
            "release_group_id": release_group_id,
            "artist": query["artist"], "album": f'{query["album"]} Edition {index}',
            "year": str(2020 + index), "tracks": query.get("tracks", []),
        } for index in (1, 2)]
    if release_id == "123e4567-e89b-42d3-a456-426614174020":
        return []
    if not release_id:
        if query["album"] in {"Safe Match", "Sequential First", "Sequential Second", "Provider Error"}:
            time.sleep(0.15)  # Keep inline matching state observable in the real-browser smoke.
        if query["album"] == "Provider Error":
            raise ProviderError("deterministic folder-queue provider error", code="fixture_error")
        base = {
            "provider_id": "queue-release-1", "artist": query["artist"], "album": query["album"],
            "tracks": [{"title": track["title"], "track_artist": track.get("artist"),
                        "position": index, "medium_position": 1,
                        "length_ms": round(float(track.get("duration") or 1) * 1000)}
                       for index, track in enumerate(query.get("tracks", []), 1)],
        }
        if query["album"] == "Warning Import":
            base.update(provider_id="warning-import",album="Warning Import Chosen")
            base["tracks"]=base["tracks"][:2]
            base["tracks"][1]["title"]="Unrelated release recording"
        if query["album"].startswith("Symbol Pair"):
            base["provider_id"] = "symbol-" + query["album"]
            for track in base["tracks"]:
                track["title"] = {"Human Heart":"❤️ feat. We Are KING & Jacob Collier", "Rainbow":"🌈"}.get(track["title"],track["title"])
        if query["album"] == "Shared Selection":
            base["provider_id"] = "123e4567-e89b-42d3-a456-426614174013"
            base["tracks"][0]["length_ms"] += 10_000
            base["artwork"] = {
                "available": True, "source": "cover-art-archive", "entity": "release",
                "mbid": base["provider_id"],
                "thumbnail_url": f"https://coverartarchive.org/release/{base['provider_id']}/front-250",
            }
        if query["album"] == "Bulk Ready":
            base["provider_id"] = "123e4567-e89b-42d3-a456-426614174025"
            base["artwork"] = {
                "available": True, "source": "cover-art-archive", "entity": "release",
                "mbid": base["provider_id"],
                "thumbnail_url": f"https://coverartarchive.org/release/{base['provider_id']}/front-250",
            }
        if query["album"] == "Tied Match":
            return [base, {**base, "provider_id": "queue-release-2"}]
        if query["album"] == "Lower Match":
            base["artist"] = f'{query["artist"]} Different'
        if query["album"] in {"Sequential First", "Sequential Second"}:
            base["artist"] = f'{query["artist"]} Different'
        return [base]
    assert limit == 1
    if release_id == "123e4567-e89b-42d3-a456-426614174011":
        return [{
            "provider_id": release_id, "artist": query["artist"], "album": query["album"],
            "track_count": 0, "media": [], "tracks": [],
            "retrieval": {"search_score": None, "source": "release-id"},
        }]
    candidate = {
        "provider_id": release_id,
        "artist": query["artist"],
        "album": f'{query["album"]} (MBID Edition)' if release_id.endswith("4077") else query["album"],
        "date": "2024-03-02",
        "year": "2024",
        "release_type": "Album",
        "country": "GB",
        "track_count": len(query.get("tracks", [])),
        "media": [{"position": 1, "format": "CD", "track_count": len(query.get("tracks", []))}],
        "tracks": [
            {"title": track.get("title"), "position": index, "medium_position": 1,
             "track_artist": track.get("artist"), "recording_id": f"managed-recording-{index}"}
            for index, track in enumerate(query.get("tracks", []), 1)
        ],
        "artwork": {
            "available": True,
            "source": "cover-art-archive",
            "entity": "release",
            "mbid": release_id,
            "thumbnail_url": f"https://coverartarchive.org/release/{release_id}/front-250",
        },
        "retrieval": {"search_score": None, "source": "release-id"},
    }
    if release_id == "123e4567-e89b-42d3-a456-426614174012":
        candidate["artwork"] = {
            "available": False, "source": "cover-art-archive", "status": "missing",
        }
    if release_id == "123e4567-e89b-42d3-a456-426614174010":
        candidate["album"] = "BULLY"
        candidate["release_disambiguation"] = "deluxe, clean"
        candidate["tracks"] = [{
            "title": "Blessings", "track_artist": "Big Sean feat. Drake",
            "artist_credit_source": "track", "position": 1, "medium_position": 1,
            "length_ms": 1000, "recording_id": "recording-blessings-deluxe",
        }]
    if release_id == "123e4567-e89b-42d3-a456-426614174002":
        candidate["genre"] = "electronic"
        candidate["album_artist_credits"] = [{"name": query["artist"]}]
        candidate["genre_evidence"] = {
            "source": "musicbrainz-release-group-genres",
            "rule": "top positive canonical genre has at least 2 votes and strictly exceeds runner-up",
            "counts": [{"name": "electronic", "count": 4}, {"name": "rock", "count": 1}],
            "selected": "electronic",
        }
    return [candidate]


def create_app():
    with PROVIDER_LOCK:
        PROVIDER_CALLS.clear()
    app = create_cratekeep_app({
        "ARTWORK_FETCHER": deterministic_artwork_fetcher,
        "MUSICBRAINZ_PROVIDER": deterministic_musicbrainz_provider,
    })
    @app.get("/__smoke/provider-calls")
    def provider_calls():
        with PROVIDER_LOCK:
            return {"calls": dict(PROVIDER_CALLS), "total": sum(PROVIDER_CALLS.values())}
    # Deliberately slow only synthetic background-lifecycle fixtures.
    from flask import request
    import sqlite3
    @app.before_request
    def slow_background_fixture():
        if request.path.endswith('/candidates') and request.method == 'POST':
            album_id = (request.get_json(silent=True) or {}).get('album_id')
            with sqlite3.connect(app.config['APP_DB']) as db:
                row = db.execute('SELECT album FROM album_reviews WHERE id=?', (album_id,)).fetchone()
            if row and row[0].startswith('Background fixture'):
                time.sleep(2)
        if request.path.endswith('/bulk/execute') and request.method == 'POST':
            album_ids = (request.get_json(silent=True) or {}).get('album_ids') or []
            with sqlite3.connect(app.config['APP_DB']) as db:
                row = db.execute('SELECT album FROM album_reviews WHERE id=?', (album_ids[0] if album_ids else 0,)).fetchone()
            if row and row[0].startswith('Background fixture'):
                time.sleep(2)
    return app
