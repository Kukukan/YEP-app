"""Search public music catalogs that expose reusable audio under free licenses."""

import html
import json
import os
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen
from services.jamendo_source import JamendoSearcher

from domain import (
    Track,
    is_track_title_excluded,
    is_track_title_relevant,
    normalize_track_text,
)


_USER_AGENT = "YEP-Music-Controller/1.0"
_AUDIO_EXTENSIONS = {
    ".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aiff", ".opus",
}
_SEARCH_STOP_WORDS = {
    "a", "an", "and", "background", "clean", "event", "fast", "free",
    "instrumental", "minutes", "minute", "music", "no", "of", "or",
    "paced", "royalty", "vocals",
}


@dataclass(frozen=True)
class MusicCandidate:
    title: str
    url: str
    duration: float
    source: str
    source_page: str
    license_name: str
    license_url: str
    attribution: str = ""


class FreeMusicSourceSearcher:
    def __init__(self):
        self._cache: Dict[
            Tuple[Tuple[str, ...], Tuple[str, ...], Tuple[str, ...]],
            List[MusicCandidate],
        ] = {}
        self._jamendo = JamendoSearcher(os.getenv("JAMENDO_CLIENT_ID", ""))

    def search(
        self,
        query: str,
        track: Track,
        errors: List[str],
    ) -> List[MusicCandidate]:
        terms = _source_search_terms(query, track)
        if not terms:
            return []
        cache_key = (
            terms,
            tuple(track.get("exclude_terms", [])),
            tuple(track.get("relevance_terms", [])),
        )
        if cache_key in self._cache:
            return self._cache[cache_key]

        candidates: List[MusicCandidate] = []
        for source_name, search in (
            # Jamendo chỉ bật khi có JAMENDO_CLIENT_ID hợp lệ.
            # Đăng ký miễn phí tại https://devportal.jamendo.com
            # Sau khi có key: uncomment dòng dưới.
            # ("Jamendo", self._jamendo.search),
            ("Wikimedia Commons", self._search_commons),
            ("Internet Archive", self._search_archive),
        ):
            try:
                candidates.extend(search(terms, track, errors))
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
                errors.append(f"{source_name}: {str(error)[:250]}")

        self._cache[cache_key] = candidates
        return candidates

    @staticmethod
    def _search_commons(
        terms: Tuple[str, ...],
        track: Track,
        errors: List[str],
    ) -> List[MusicCandidate]:
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": "filetype:audio " + " ".join(terms[:2]),
            "gsrnamespace": "6",
            "gsrlimit": "20",
            "prop": "videoinfo",
            "viprop": "url|mediatype|metadata|extmetadata",
            "viextmetadatafilter": (
                "License|LicenseShortName|LicenseUrl|Artist|Credit"
            ),
            "format": "json",
        }
        data = _fetch_json(
            "https://commons.wikimedia.org/w/api.php?" + urlencode(params)
        )
        pages = data.get("query", {}).get("pages", {})
        candidates = []
        for page in pages.values():
            file_info = (page.get("videoinfo") or [{}])[0]
            title = page.get("title", "").removeprefix("File:")
            duration = _commons_duration(file_info)
            url = file_info.get("url", "")
            license_info = _commons_license(file_info.get("extmetadata", {}))
            if (
                not title
                or is_track_title_excluded(title, track)
                or not url
                or not _is_commons_download_url(url)
                or duration is None
                or not license_info
                or not _is_audio_url(url)
            ):
                continue
            license_name, license_url, attribution = license_info
            candidates.append(
                MusicCandidate(
                    title=title,
                    url=url,
                    duration=duration,
                    source="Wikimedia Commons",
                    source_page=(
                        file_info.get("descriptionurl")
                        or page.get("descriptionurl", "")
                    ),
                    license_name=license_name,
                    license_url=license_url,
                    attribution=attribution,
                )
            )
        return candidates

    @staticmethod
    def _search_archive(
        terms: Tuple[str, ...],
        track: Track,
        errors: List[str],
    ) -> List[MusicCandidate]:
        title_terms = " OR ".join(f'"{term}"' for term in terms)
        params = {
            "q": f"mediatype:audio AND title:({title_terms})",
            "fl[]": ["identifier", "title", "licenseurl", "collection"],
            "rows": "20",
            "page": "1",
            "output": "json",
        }
        search_url = (
            "https://archive.org/advancedsearch.php?"
            + urlencode(params, doseq=True)
        )
        data = _fetch_json(search_url)
        documents = data.get("response", {}).get("docs", [])
        candidates = []
        for document in documents:
            identifier = document.get("identifier")
            if not identifier:
                continue
            document_title = str(document.get("title") or "")
            if is_track_title_excluded(document_title, track):
                continue
            item_url = "https://archive.org/metadata/" + quote(str(identifier))
            try:
                item = _fetch_json(item_url)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
                errors.append(f"Internet Archive item {identifier}: {str(error)[:200]}")
                continue
            metadata = item.get("metadata", {})
            license_info = _archive_license(metadata)
            if not license_info:
                continue
            title = str(metadata.get("title") or document.get("title") or "")
            if not title or is_track_title_excluded(title, track):
                continue
            license_name, license_url, attribution = license_info
            source_page = f"https://archive.org/details/{quote(str(identifier))}"
            for file_info in item.get("files", []):
                filename = file_info.get("name", "")
                duration = _as_duration(file_info.get("length"))
                if (
                    file_info.get("source") != "original"
                    or not _is_audio_url(filename)
                    or duration is None
                ):
                    continue
                candidates.append(
                    MusicCandidate(
                        title=title,
                        url=(
                            "https://archive.org/download/"
                            + quote(str(identifier))
                            + "/"
                            + quote(filename, safe="")
                        ),
                        duration=duration,
                        source="Internet Archive",
                        source_page=source_page,
                        license_name=license_name,
                        license_url=license_url,
                        attribution=attribution,
                    )
                )
        return candidates


def _fetch_json(url: str) -> dict:
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    with urlopen(request, timeout=12) as response:
        return json.loads(response.read().decode("utf-8"))


_MUSIC_KEYWORDS = {
    "piano", "jazz", "rock", "pop", "edm", "house", "disco", "funk",
    "dance", "party", "celebration", "fanfare", "orchestral", "epic",
    "ambient", "cinematic", "energetic", "suspense", "drumroll",
    "strings", "percussion", "classical", "acoustic", "electronic",
    "synth", "trance", "techno", "drum", "bass", "guitar", "violin",
    "trumpet", "quiz", "trivia", "game", "challenge", "upbeat",
    "playful", "happy", "cheerful", "toast", "cheers", "reveal",
    "prize", "lucky", "wheel", "tension", "mystery", "dramatic",
    "victory", "triumph", "award", "winner", "heroic", "battle",
    "brass", "symphony", "groove",
}


def _source_search_terms(query: str, track: Track) -> Tuple[str, ...]:
    query_words = (
        query.casefold()
        .replace(",", " ")
        .replace(".", " ")
        .replace("-", " ")
        .split()
    )

    # Ưu tiên 1: giữ đúng từ khóa nhạc có trong query gốc
    query_seeds = [w for w in query_words if w in _MUSIC_KEYWORDS and len(w) >= 3]
    if query_seeds:
        return tuple(query_seeds[:2])

    # Ưu tiên 2: query ngắn (1-2 từ) → dùng luôn
    if 0 < len(query_words) <= 2:
        meaningful = [
            w for w in query_words
            if len(w) >= 3 and w not in _SEARCH_STOP_WORDS
        ]
        if meaningful:
            return tuple(meaningful[:2])

    # Ưu tiên 3: fallback sang relevance terms
    relevance_words = " ".join(
        track.get("relevance_terms", [])
    ).casefold().split()
    seeds = [w for w in relevance_words if w in _MUSIC_KEYWORDS]
    if seeds:
        return tuple(seeds[:2])

    # Cuối cùng
    for w in query_words:
        if len(w) >= 5 and w not in _SEARCH_STOP_WORDS and not w.isdigit():
            return (w,)
    return ()


def _as_duration(value) -> Optional[float]:
    try:
        if isinstance(value, str) and ":" in value:
            parts = [float(part) for part in value.split(":")]
            duration = 0.0
            for part in parts:
                duration = duration * 60 + part
            return duration
        return float(value)
    except (TypeError, ValueError):
        return None


def _commons_duration(file_info: dict) -> Optional[float]:
    duration = _as_duration(file_info.get("duration"))
    if duration is not None:
        return duration
    for metadata in file_info.get("metadata", []):
        if metadata.get("name") == "length":
            duration = _as_duration(metadata.get("value"))
            if duration is not None:
                return duration
    return None


def _is_audio_url(value: str) -> bool:
    path = value.split("?", 1)[0].casefold()
    return any(path.endswith(extension) for extension in _AUDIO_EXTENSIONS)


def _is_commons_download_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and parsed.hostname == "upload.wikimedia.org"


def _metadata_text(metadata: dict, key: str) -> str:
    value = metadata.get(key, {})
    if isinstance(value, dict):
        value = value.get("value", "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", str(value)))).strip()


def _license_data(
    license_code: str,
    license_name: str,
    license_url: str,
) -> Optional[Tuple[str, str]]:
    code = license_code.casefold().strip()
    name = license_name.casefold().strip()
    url = license_url.casefold().strip()

    # Reject mọi license NonCommercial
    if (
        "by-nc" in code
        or "by-nc" in name
        or "/by-nc" in url
        or "noncommercial" in name
        or "non-commercial" in name
    ):
        return None

    # Public Domain / CC0
    if (
        code in {"pd", "cc0"}
        or "public domain" in name
        or "publicdomain/zero" in url
        or "publicdomain/mark" in url
    ):
        return (
            "Public domain / CC0",
            license_url or "https://creativecommons.org/publicdomain/zero/1.0/",
        )

    # CC BY, CC BY-SA, CC BY-ND — đều OK cho playback
    if (
        code.startswith("cc-by")
        or "cc by" in name
        or "cc-by" in name
        or "/licenses/by" in url
        or "creative commons attribution" in name
    ):
        return license_name or license_code or "CC BY", license_url

    return None


# Backwards-compatible alias — music_download_service.py import tên này
verified_reuse_license = _license_data


def _commons_license(metadata: dict):
    license_code = _metadata_text(metadata, "License")
    license_name = _metadata_text(metadata, "LicenseShortName")
    license_url = _metadata_text(metadata, "LicenseUrl")
    accepted = _license_data(license_code, license_name, license_url)
    if not accepted:
        return None
    attribution = " | ".join(
        value
        for value in (
            _metadata_text(metadata, "Artist"),
            _metadata_text(metadata, "Credit"),
        )
        if value
    )
    return accepted[0], accepted[1], attribution


def _archive_license(metadata: dict):
    license_url = str(metadata.get("licenseurl") or metadata.get("license_url") or "")
    license_code = str(metadata.get("license") or "")
    license_name = str(metadata.get("rights") or "")
    accepted = _license_data(license_code, license_name, license_url)

    attribution = " | ".join(
        str(value).strip()
        for value in (
            metadata.get("creator"),
            metadata.get("artist"),
            metadata.get("uploader"),
        )
        if value
    )

    if accepted:
        return accepted[0], accepted[1], attribution

    # Fallback: collection PD của IA
    collection = metadata.get("collection") or []
    if isinstance(collection, str):
        collection = [collection]
    collection_text = " ".join(str(c) for c in collection).casefold()
    PD_COLLECTIONS = (
        "publicdomain", "public_domain",
        "78rpm", "georgeblood", "great78",
        "netlabels",
    )
    if any(k in collection_text for k in PD_COLLECTIONS):
        return "Public domain (assumed)", "", attribution

    return None