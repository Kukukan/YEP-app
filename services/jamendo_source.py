"""Jamendo adapter — CC music catalog.

Signature search(terms, track, errors) khớp với FreeMusicSourceSearcher.
Lazy import tránh circular với free_music_sources.
"""
from __future__ import annotations
from typing import List
from urllib.parse import urlencode


class JamendoSearcher:
    API = "https://api.jamendo.com/v3.0/tracks/"

    def __init__(self, client_id: str = ""):
        self._client_id = client_id

    @property
    def available(self) -> bool:
        return bool(self._client_id)

    def search(self, terms, track, errors):
        # Lazy import để tránh circular
        from services.free_music_sources import MusicCandidate, _fetch_json

        if not self.available or not terms:
            return []

        min_dur = int(track.get("min_dur", 60))
        max_dur = int(track.get("max_dur", 480))

        params = {
            "client_id": self._client_id,
            "format": "json",
            "limit": "20",
            "search": " ".join(terms),
            "durationbetween": f"{min_dur}_{max_dur}",
            "audioformat": "mp32",
            "license": "ccby,ccby-sa,cc0",
            "audio": "1",
            "include": "licenses",
            "order": "relevance",
        }

        try:
            data = _fetch_json(self.API + "?" + urlencode(params))
        except Exception as e:
            errors.append(f"Jamendo: {str(e)[:200]}")
            return []

        headers = data.get("headers", {})
        code = headers.get("code", 0)
        if code not in (0, None):
            errors.append(
                f"Jamendo code {code}: {headers.get('error_message', '')[:100]}"
            )
            return []

        out: List = []
        for r in data.get("results", []):
            try:
                url = r.get("audio") or r.get("audiodownload")
                if not url:
                    continue
                try:
                    duration = int(float(r.get("duration") or 0))
                except (TypeError, ValueError):
                    continue
                if not (min_dur <= duration <= max_dur):
                    continue
                lic_url = (r.get("license_ccurl") or "").casefold()
                if "publicdomain/zero" in lic_url or "/zero/" in lic_url:
                    lic_name = "Public domain / CC0"
                elif "/by/" in lic_url or "/by-sa/" in lic_url:
                    lic_name = r.get("license_name") or "CC BY"
                else:
                    continue
                out.append(
                    MusicCandidate(
                        title=r.get("name", ""),
                        url=url,
                        duration=duration,
                        source="Jamendo",
                        source_page=r.get("shareurl", ""),
                        license_name=lic_name,
                        license_url=r.get("license_ccurl", ""),
                        attribution=r.get("artist_name", ""),
                    )
                )
            except Exception:
                continue
        return out