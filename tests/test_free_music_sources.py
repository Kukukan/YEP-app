import unittest
from unittest.mock import patch

from services.free_music_sources import (
    FreeMusicSourceSearcher,
    _archive_license,
    _commons_duration,
    _commons_license,
)


class FreeMusicSourceTests(unittest.TestCase):
    def test_commons_accepts_public_domain_and_attribution_licenses(self):
        attribution = _commons_license(
            {
                "License": {"value": "cc-by-4.0"},
                "LicenseShortName": {"value": "CC BY 4.0"},
                "LicenseUrl": {
                    "value": "https://creativecommons.org/licenses/by/4.0/"
                },
                "Artist": {"value": "<a href='/wiki/Artist'>Composer</a>"},
            }
        )
        noncommercial = _commons_license(
            {
                "License": {"value": "cc-by-nc-4.0"},
                "LicenseShortName": {"value": "CC BY-NC 4.0"},
                "LicenseUrl": {
                    "value": "https://creativecommons.org/licenses/by-nc/4.0/"
                },
            }
        )

        self.assertEqual(attribution[0], "CC BY 4.0")
        self.assertIn("Composer", attribution[2])
        self.assertIsNone(noncommercial)

    def test_archive_rejects_items_without_explicit_reuse_rights(self):
        public_domain = _archive_license(
            {
                "licenseurl": "https://creativecommons.org/publicdomain/zero/1.0/",
                "creator": "Composer",
            }
        )
        unknown = _archive_license({"title": "Royalty Free Music"})

        self.assertEqual(public_domain[0], "Public domain / CC0")
        self.assertIsNone(unknown)

    def test_commons_reads_audio_duration_from_media_metadata(self):
        self.assertEqual(
            _commons_duration(
                {
                    "metadata": [
                        {"name": "length", "value": 253.75},
                    ]
                }
            ),
            253.75,
        )

    def test_search_collects_only_licensed_audio_with_known_duration(self):
        commons_response = {
            "query": {
                "pages": {
                    "1": {
                        "title": "File:Award Fanfare.mp3",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Award_Fanfare.mp3",
                        "videoinfo": [
                            {
                                "url": "https://upload.wikimedia.org/award-fanfare.mp3",
                                "duration": 240,
                                "descriptionurl": "https://commons.wikimedia.org/wiki/File:Award_Fanfare.mp3",
                                "extmetadata": {
                                    "License": {"value": "cc0"},
                                    "LicenseShortName": {"value": "CC0"},
                                    "LicenseUrl": {
                                        "value": "https://creativecommons.org/publicdomain/zero/1.0/"
                                    },
                                },
                            }
                        ],
                    },
                    "2": {
                        "title": "File:Unknown License.mp3",
                        "videoinfo": [
                            {
                                "url": "https://upload.wikimedia.org/unknown.mp3",
                                "duration": 240,
                                "extmetadata": {},
                            }
                        ],
                    },
                    "3": {
                        "title": "File:External Host Piano.mp3",
                        "videoinfo": [
                            {
                                "url": "https://example.com/piano.mp3",
                                "duration": 240,
                                "extmetadata": {
                                    "License": {"value": "cc0"},
                                    "LicenseShortName": {"value": "CC0"},
                                    "LicenseUrl": {
                                        "value": "https://creativecommons.org/publicdomain/zero/1.0/"
                                    },
                                },
                            }
                        ],
                    },
                }
            }
        }
        archive_search = {
            "response": {
                "docs": [
                    {
                        "identifier": "licensed-item",
                        "title": "Award Orchestra",
                        "licenseurl": "https://creativecommons.org/licenses/by/4.0/",
                    }
                ]
            }
        }
        archive_item = {
            "metadata": {
                "title": "Award Orchestra",
                "licenseurl": "https://creativecommons.org/licenses/by/4.0/",
                "creator": "Composer",
            },
            "files": [
                {
                    "name": "award-orchestra.ogg",
                    "source": "original",
                    "length": "245.0",
                },
                {
                    "name": "cover.jpg",
                    "source": "original",
                    "length": "245.0",
                },
            ],
        }
        source = FreeMusicSourceSearcher()
        errors = []

        with patch(
            "services.free_music_sources._fetch_json",
            side_effect=[commons_response, archive_search, archive_item],
        ):
            candidates = source.search(
                "award ceremony fanfare instrumental",
                {
                    "title": "Award Fanfare",
                    "min_dur": 180,
                    "max_dur": 300,
                    "fallback_max_dur": 360,
                    "exclude_terms": ["birthday"],
                    "relevance_terms": ["award", "fanfare"],
                    "query": "award ceremony fanfare instrumental",
                },
                errors,
            )

        self.assertEqual(errors, [])
        self.assertEqual(len(candidates), 2)
        self.assertEqual(
            {candidate.source for candidate in candidates},
            {"Wikimedia Commons", "Internet Archive"},
        )
        self.assertTrue(all(candidate.duration >= 240 for candidate in candidates))
        archive_candidate = next(
            candidate for candidate in candidates
            if candidate.source == "Internet Archive"
        )
        self.assertIn("award-orchestra.ogg", archive_candidate.url)
        self.assertIn("Composer", archive_candidate.attribution)

    def test_source_search_caches_results_for_repeated_queries(self):
        source = FreeMusicSourceSearcher()
        with patch.object(source, "_search_commons", return_value=[]) as commons, patch.object(
            source,
            "_search_archive",
            return_value=[],
        ) as archive:
            track = {
                "title": "Award Fanfare",
                "relevance_terms": ["award", "fanfare"],
            }
            source.search("award fanfare instrumental", track, [])
            source.search("award fanfare instrumental", track, [])

        commons.assert_called_once()
        archive.assert_called_once()

    def test_search_reports_source_progress_and_contextual_error(self):
        source = FreeMusicSourceSearcher()
        progress = []
        errors = []
        track = {
            "title": "Award Fanfare",
            "relevance_terms": ["award", "fanfare"],
        }
        with patch.object(
            source,
            "_search_commons",
            side_effect=TimeoutError("timed out"),
        ), patch.object(source, "_search_archive", return_value=[]):
            source.search(
                "award fanfare instrumental",
                track,
                errors,
                on_progress=progress.append,
            )

        self.assertTrue(any("Wikimedia Commons" in item for item in progress))
        self.assertTrue(any("Internet Archive" in item for item in progress))
        self.assertIn("Wikimedia Commons search: timed out", errors)


if __name__ == "__main__":
    unittest.main()
