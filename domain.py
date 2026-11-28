"""Session configuration and business rules for the music controller."""

from typing import Dict, Iterable, List, Optional, Tuple, TypedDict


class Track(TypedDict):
    title: str
    dur: str
    min_dur: int
    max_dur: int
    fallback_max_dur: int
    exclude_terms: List[str]
    relevance_terms: List[str]
    query: str


class Session(TypedDict):
    name: str
    short: str
    color: str
    default_volume: int
    tracks: List[Track]


PLAYBACK_START_GRACE_SECONDS = 5
PLAYBACK_END_TOLERANCE_SECONDS = 1
MAX_SESSION_DURATION_SECONDS = 30 * 60


COMMON_EXCLUDED_TRACK_TERMS = [
    "birthday",
    "sinh nhật",
    "kids",
    "children",
    "thiếu nhi",
    "hoạt hình",
    "cartoon",
    "toddler",
    "nursery",
    "lullaby",
    "karaoke",
    "meditation",
    "sleep",
    "sad",
    "crying",
    "sound effect",
    "timer",
    "parody",
    "meme",
    "prank",
    "explicit",
    "uncensored",
    "podcast",
    "podcasts",
    "talk show",
    "talk shows",
    "talkshow",
    "talkshows",
    "interview",
    "interviews",
    "spoken word",
    "audiobook",
    "audiobooks",
    "audio book",
    "audio books",
    "lecture",
    "lectures",
    "discussion",
    "discussions",
    "conversation",
    "conversations",
]

SESSION_RELEVANCE_TERMS = {
    "khai_mac": [
        "welcome", "opening", "ceremony", "corporate event", "entrance",
    ],
    "trao_thuong": [
        "award", "awards", "award ceremony", "awards ceremony",
        "recognition", "achievement", "award winner", "winner reveal",
        "triumph",
    ],
    "game1": [
        "quiz", "trivia", "game show", "team challenge", "competition",
        "contest", "showdown",
    ],
    "game2": [
        "team party", "team challenge", "party game", "game", "bingo",
        "guess the song", "quiz", "trivia", "competition",
    ],
    "quay_thuong": [
        "lucky draw", "prize", "wheel", "winner reveal", "drumroll",
        "prize draw", "grand prize", "lucky wheel",
    ],
    "khai_tiec": [
        "party", "celebration", "toast", "cheers", "dance floor", "disco",
        "festive", "year end", "yep",
    ],
}

SESSION_EXCLUDED_TRACK_TERMS = {
    "khai_mac": [
        "edm", "electronic dance", "techno", "trance", "dubstep", "trap",
        "hip hop", "hip-hop", "rap", "hard rock", "heavy metal", "club mix",
        "game show", "horror",
    ],
    "trao_thuong": [
        "edm", "electronic dance", "techno", "dubstep", "trap", "hip hop",
        "hip-hop", "rap", "hard rock", "heavy metal", "club mix", "disco",
    ],
    "game1": [
        "lullaby", "romantic", "love song", "meditation", "sleep music",
        "relaxing piano", "wedding",
    ],
    "game2": [
        "lullaby", "romantic", "love song", "meditation", "sleep music",
        "wedding", "hard rock", "heavy metal", "trap", "hip hop", "hip-hop",
        "rap",
    ],
    "quay_thuong": [
        "romantic", "love song", "meditation", "sleep music", "wedding",
        "comedy", "prank", "disco", "dance pop",
    ],
    "khai_tiec": [
        "lullaby", "meditation", "sleep music", "sad", "wedding",
        "hard rock", "heavy metal", "trap", "hip hop", "hip-hop", "rap",
    ],
}


def create_session_tracks(
    entries: List[Tuple[str, str]],
    session_key: str,
) -> List[Track]:
    if session_key not in SESSION_RELEVANCE_TERMS:
        raise ValueError(f"Unknown session key: {session_key}")
    return [
        {
            "title": title,
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "exclude_terms": (
                list(COMMON_EXCLUDED_TRACK_TERMS)
                + list(SESSION_EXCLUDED_TRACK_TERMS[session_key])
            ),
            "relevance_terms": list(SESSION_RELEVANCE_TERMS[session_key]),
            "query": query,
        }
        for title, query in entries
    ]


SESSIONS: Dict[str, Session] = {
    "khai_mac": {"name": "1. KHAI MẠC", "short": "KHAI MẠC", "color": "#1A5276", "default_volume": 30, "tracks": create_session_tracks([
        ("Welcome Piano - Chào Mừng", "elegant warm welcome corporate event background piano music royalty free 4 minutes"),
        ("Uplifting Strings - Trang Trọng", "uplifting corporate opening ceremony piano strings background music royalty free"),
        ("Positive Piano - Khởi Đầu Mới", "hopeful positive opening ceremony piano background music royalty free"),
        ("Elegant Jazz - Đón Khách", "polished soft jazz welcome corporate event background music royalty free"),
        ("Inspirational Piano - Truyền Cảm Hứng", "inspiring piano corporate opening ceremony background music royalty free"),
        ("Cinematic Welcome - Khai Mạc", "cinematic uplifting opening ceremony piano strings background music royalty free"),
    ], "khai_mac")},
    "trao_thuong": {"name": "2. TRAO THƯỞNG", "short": "TRAO THƯỞNG", "color": "#B7950B", "default_volume": 55, "tracks": create_session_tracks([
        ("Award Fanfare - Vinh Danh", "elegant award ceremony fanfare orchestral winner entrance background music royalty free"),
        ("Triumphant Victory - Chiến Thắng", "triumphant award victory celebration orchestral background music royalty free"),
        ("Recognition Orchestra - Ghi Nhận", "inspiring recognition awards ceremony background orchestral music royalty free"),
        ("Uplifting Success - Thành Công", "uplifting success celebration corporate awards background music royalty free"),
        ("Cinematic Awards - Vinh Quang", "cinematic awards presentation strings brass background music royalty free"),
        ("Grand Achievement - Tự Hào", "grand achievement celebration orchestral award fanfare background music royalty free"),
    ], "trao_thuong")},
    "game1": {"name": "3. GAME 1", "short": "GAME 1", "color": "#7C3AED", "default_volume": 60, "tracks": create_session_tracks([
        ("Quiz Show Groove - Đố Vui", "clean energetic quiz show game background music royalty free"),
        ("Fast Trivia Challenge - Thử Thách", "upbeat fast paced trivia game show music royalty free"),
        ("Game Show Tension - Kịch Tính", "playful game show suspense build music no timer voice royalty free"),
        ("Competition Energy - Thi Đấu", "high energy team competition game music clean drums brass royalty free"),
        ("Team Challenge Beat - Đồng Đội", "upbeat team challenge game show background music royalty free"),
        ("Quiz Finale - Bứt Phá", "exciting quiz round finale game show music clean royalty free"),
    ], "game1")},
    "game2": {"name": "4. GAME 2", "short": "GAME 2", "color": "#0E7490", "default_volume": 60, "tracks": create_session_tracks([
        ("Team Party Groove - Kết Nối", "upbeat team party challenge funky music clean royalty free"),
        ("Playful Funk Challenge - Vui Nhộn", "playful sophisticated funk game background music royalty free"),
        ("Upbeat Party Instrumental - Sôi Động", "lively upbeat party groove clean corporate event music royalty free"),
        ("Cheerful Competition - Cạnh Tranh", "cheerful team competition game music brass percussion royalty free"),
        ("Dance Game Groove - Nhịp Điệu", "energetic dance game funky pop music clean royalty free"),
        ("Feel-Good Celebration - Hứng Khởi", "feel good celebration upbeat party background music royalty free"),
    ], "game2")},
    "quay_thuong": {"name": "5. QUAY THƯỞNG", "short": "QUAY THƯỞNG", "color": "#DB2777", "default_volume": 60, "tracks": create_session_tracks([
        ("Lucky Draw Suspense - Hồi Hộp", "lucky draw suspense rising orchestral background music royalty free"),
        ("Wheel Spin Build - Vòng Quay", "wheel spin prize draw anticipation rhythmic suspense music royalty free"),
        ("Drumroll Anticipation - Trống Hội", "drumroll anticipation prize ceremony percussion music royalty free"),
        ("Winner Reveal Fanfare - Công Bố", "winner reveal fanfare triumphant background music royalty free"),
        ("Mystery Prize Reveal - Bí Ẩn", "mystery prize reveal elegant suspense strings music royalty free"),
        ("Grand Prize Celebration - Giải Thưởng", "grand prize draw ceremony tension build winner fanfare music royalty free"),
    ], "quay_thuong")},
    "khai_tiec": {"name": "6. KHAI TIỆC", "short": "KHAI TIỆC", "color": "#C0392B", "default_volume": 75, "tracks": create_session_tracks([
        ("Party Opening Groove - Khai Tiệc", "elegant upbeat party opening celebration background music royalty free"),
        ("Celebration Dance Pop - Bùng Nổ", "upbeat celebratory dance pop clean event party music royalty free"),
        ("Cheers & Toast Groove - Nâng Ly", "festive cheers toast celebration groove music royalty free"),
        ("Dance Floor Energy - Sôi Nổi", "polished dance floor energy funky party background music royalty free"),
        ("Festive Disco Funk - Rộn Ràng", "festive disco funk upbeat corporate celebration music royalty free"),
        ("YEP Celebration Finale - Đêm Tiệc", "year end party celebration uplifting dance music royalty free"),
    ], "khai_tiec")},
}


def normalize_track_text(value: str) -> str:
    return " ".join(
        "".join(
            character if character.isalnum() else " "
            for character in value.casefold()
        ).split()
    )


def _contains_any_term(title: str, terms: List[str]) -> bool:
    normalized_title = f" {normalize_track_text(title)} "
    normalized_terms = [normalize_track_text(term) for term in terms]
    return any(
        term and f" {term} " in normalized_title
        for term in normalized_terms
    )


def is_track_title_excluded(title: str, track: Track) -> bool:
    return _contains_any_term(title, track.get("exclude_terms", []))


def is_track_title_relevant(title: str, track: Track) -> bool:
    relevance_terms = track.get("relevance_terms", [])
    return not relevance_terms or _contains_any_term(title, relevance_terms)


def select_video_in_duration_range(
    entries,
    min_duration,
    max_duration,
    excluded_terms=None,
    relevance_terms=None,
):
    excluded_terms = excluded_terms or []
    relevance_terms = relevance_terms or []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title") or "")
        if (excluded_terms or relevance_terms) and not title.strip():
            continue
        if _contains_any_term(title, excluded_terms):
            continue
        if relevance_terms and not _contains_any_term(title, relevance_terms):
            continue
        duration = entry.get("duration")
        if duration is None:
            continue
        try:
            if not min_duration <= float(duration) <= max_duration:
                continue
        except (TypeError, ValueError):
            continue

        url = entry.get("webpage_url")
        if not url:
            video_id = entry.get("id") or entry.get("url")
            if not video_id:
                continue
            video_id = str(video_id)
            if len(video_id) == 11 and "://" not in video_id:
                url = f"https://www.youtube.com/watch?v={video_id}"
            elif "://" in video_id:
                url = video_id
        if url:
            return url
    return None


def is_track_duration_valid(duration, track: Track, max_duration=None) -> bool:
    upper_bound = track["max_dur"] if max_duration is None else max_duration
    return duration is not None and track["min_dur"] <= duration <= upper_bound


def is_track_title_valid(title: str, track: Track) -> bool:
    return not is_track_title_excluded(title, track) and is_track_title_relevant(
        title,
        track,
    )


def session_duration_seconds(durations: Iterable[Optional[float]]) -> float:
    return sum(duration or 0 for duration in durations)


def should_advance_track(mode, elapsed, duration) -> bool:
    if mode != "stopped" or elapsed < PLAYBACK_START_GRACE_SECONDS:
        return False
    return duration is not None and elapsed >= duration - PLAYBACK_END_TOLERANCE_SECONDS
