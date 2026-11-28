"""Search public music catalogs that expose reusable audio under free licenses."""

import html
import json
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

from domain import (
    Track,
    is_track_title_excluded,
    is_track_title_relevant,
    normalize_track_text,
)


_USER_AGENT = "YEP-Music-Controller/1.0"
_AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".ogg",
    ".oga",
    ".flac",
    ".m4a",
    ".aiff",
    ".opus",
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
            "gsrlimit": "3",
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
                or not is_track_title_relevant(title, track)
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
            "q": f"mediatype:audio AND title:({title_terms}) AND licenseurl:*",
            "fl[]": ["identifier", "title", "licenseurl"],
            "rows": "5",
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
            indexed_license = _license_data(
                "",
                "",
                str(document.get("licenseurl") or ""),
            )
            if (
                is_track_title_excluded(document_title, track)
                or not is_track_title_relevant(document_title, track)
                or not indexed_license
            ):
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
            if (
                not title
                or is_track_title_excluded(title, track)
                or not is_track_title_relevant(title, track)
            ):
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


def _source_search_terms(query: str, track: Track) -> Tuple[str, ...]:
    normalized_query = normalize_track_text(query)
    preferred = []
    for term in track.get("relevance_terms", []):
        normalized_term = normalize_track_text(term)
        if normalized_term and f" {normalized_term} " in f" {normalized_query} ":
            preferred.append(normalized_term)
    words = [
        word for word in normalized_query.split()
        if word not in _SEARCH_STOP_WORDS and not word.isdigit()
    ]
    prioritized = preferred[:1]
    if len(preferred) > 1:
        prioritized.append(preferred[-1])
    terms = []
    for normalized_term in prioritized + preferred[1:-1] + words:
        if (
            normalized_term
            and normalized_term not in terms
            and len(terms) < 4
        ):
            terms.append(normalized_term)
    return tuple(terms)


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


def _license_data(license_code: str, license_name: str, license_url: str):
    code = license_code.casefold().strip()
    name = license_name.casefold().strip()
    url = license_url.casefold().strip()
    is_public_domain = (
        code in {"pd", "cc0"}
        or "public domain" in name
        or "publicdomain/zero" in url
        or "publicdomain/mark" in url
    )
    is_cc_by = (
        (code.startswith("cc-by-") or "/licenses/by/" in url)
        and "by-sa" not in code
        and "by-nc" not in code
        and "by-nd" not in code
        and "/by-sa/" not in url
        and "/by-nc" not in url
        and "/by-nd" not in url
    )
    if is_public_domain:
        return "Public domain / CC0", license_url or "https://creativecommons.org/publicdomain/zero/1.0/"
    if is_cc_by:
        return license_name or license_code, license_url
    return None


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
    if not accepted:
        return None
    attribution = " | ".join(
        str(value).strip()
        for value in (
            metadata.get("creator"),
            metadata.get("artist"),
            metadata.get("uploader"),
        )
        if value
    )
    return accepted[0], accepted[1], attribution
