"""Session configuration and business rules for the music controller."""

from dataclasses import dataclass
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


@dataclass
class DownloadResult:
    successful_tracks: int
    failed_tracks: List[str]
    last_error: str
    errors: List[str]


PLAYBACK_START_GRACE_SECONDS = 5
PLAYBACK_END_TOLERANCE_SECONDS = 1
MAX_SESSION_DURATION_SECONDS = 30 * 60


COMMON_EXCLUDED_TRACK_TERMS = [
    # Nội dung phản cảm
    "explicit", "uncensored", "porn", "xxx", "nsfw",
    "horror", "gore",
    # Không phải nhạc (spoken content)
    "podcast", "talk show", "interview", "audiobook", 
    "spoken word", "speech", "lecture", "sermon", "sermons",
    # Tutorial / Review / Reaction / Vlog / Phân tích
    "tutorial", "tutorials", "lesson", "lessons", "how to", 
    "learn", "learning", "course", "courses", "masterclass", 
    "beginner", "explained", "walkthrough", "review", "reviews", 
    "reaction", "reactions", "commentary", "vlog", "vlogs",
    "gameplay", "playthrough", "let's play", "unboxing", 
    "analysis", "essay", "documentary", "history of", 
    "how it works", "breakdown", "explanation", "tech", "setup",
    # Trailer / teaser phim
    "trailer", "trailers", "teaser", "teasers", "sneak peek",
    # Thiếu nhi
    "kids", "children", "thiếu nhi", "cartoon",
    # Dịp hoặc bản phối không phù hợp chương trình
    "birthday", "happy birthday", "sinh nhật", "club mix",
    # Hiệu ứng âm thanh / Tiếng ồn
    "sound effect", "timer", "asmr", "white noise", "rain sounds",
    # Không phù hợp với không khí Year End Party
    "dark", "darkness", "gloom", "gloomy", "somber", "melancholy",
    "melancholic", "sad", "sadness", "depressing", "depression",
    "funeral", "mourning", "doom", "dystopian", "ominous", "creepy",
    "eerie", "sinister", "haunting", "nightmare", "tragic", "tragedy",
]


SESSION_RELEVANCE_TERMS = {
    "khai_mac": [
        "piano", "orchestral", "strings", "ambient", "classical",
        "cinematic", "elegant", "warm", "uplifting", "soft",
        "welcome", "inspirational", "gentle",
    ],
    "trao_thuong": [
        "fanfare", "triumphant", "victory", "heroic", "award",
        "ceremony", "epic", "glory", "grand", "majestic",
        "cinematic", "brass", "symphony", "orchestral",
    ],
    "game1": [
        "quiz", "trivia", "game show", "upbeat", "energetic",
        "competition", "electronic", "synth", "drum", "percussion",
        "exciting", "playful",
    ],
    "game2": [
        "funk", "groove", "dance", "party", "disco", "pop",
        "cheerful", "celebration", "upbeat", "energetic",
    ],
    "quay_thuong": [
        "suspense", "tension", "dramatic", "mystery", "cinematic",
        "drumroll", "orchestral", "strings", "anticipation", "build",
    ],
    "khai_tiec": [
        "edm", "dance", "house", "disco", "party", "funk",
        "groove", "electronic", "celebration", "upbeat", "energetic",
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
            "dur": "2.5-5 phút",
            "min_dur": 150,           # 2.5 phút (để pass test 15-30 phút)
            "max_dur": 300,           # 5 phút
            "fallback_max_dur": 600,  # 10 phút (fallback)
            "exclude_terms": list(COMMON_EXCLUDED_TRACK_TERMS),
            "relevance_terms": list(SESSION_RELEVANCE_TERMS[session_key]),
            "query": query,
        }
        for title, query in entries
    ]


SESSIONS: Dict[str, Session] = {
    "khai_mac": {"name": "1. KHAI MẠC", "short": "KHAI MẠC", "color": "#1A5276", "default_volume": 30, "tracks": create_session_tracks([
        ("Welcome Piano - Chào Mừng",             "cinematic piano elegant"),
        ("Uplifting Strings - Trang Trọng",       "orchestral strings uplifting"),
        ("Positive Piano - Khởi Đầu Mới",         "ambient cinematic warm"),
        ("Elegant Jazz - Đón Khách",              "jazz piano lounge"),
        ("Inspirational Piano - Truyền Cảm Hứng", "classical orchestral inspiring"),
        ("Cinematic Welcome - Khai Mạc",          "cinematic epic welcome"),
    ], "khai_mac")},

    "trao_thuong": {"name": "2. TRAO THƯỞNG", "short": "TRAO THƯỞNG", "color": "#B7950B", "default_volume": 55, "tracks": create_session_tracks([
        ("Award Fanfare - Vinh Danh",        "fanfare triumphant orchestral"),
        ("Triumphant Victory - Chiến Thắng", "victory heroic cinematic"),
        ("Recognition Orchestra - Ghi Nhận", "award ceremony orchestral"),
        ("Uplifting Success - Thành Công",   "brass symphony triumph"),
        ("Cinematic Awards - Vinh Quang",    "cinematic glory grand"),
        ("Grand Achievement - Tự Hào",       "epic triumphant majestic"),
    ], "trao_thuong")},

    "game1": {"name": "3. GAME 1", "short": "GAME 1", "color": "#7C3AED", "default_volume": 60, "tracks": create_session_tracks([
        ("Quiz Show Groove - Đố Vui",        "electronic quiz upbeat"),
        ("Fast Trivia Challenge - Thử Thách", "upbeat game show"),
        ("Game Show Tension - Kịch Tính",    "energetic electronic dramatic"),
        ("Competition Energy - Thi Đấu",     "percussion drum powerful"),
        ("Team Challenge Beat - Đồng Đội",   "synth electronic playful"),
        ("Quiz Finale - Bứt Phá",            "rock electronic energetic"),
    ], "game1")},

    "game2": {"name": "4. GAME 2", "short": "GAME 2", "color": "#0E7490", "default_volume": 60, "tracks": create_session_tracks([
        ("Team Party Groove - Kết Nối",          "funk groove party"),
        ("Playful Funk Challenge - Vui Nhộn",    "party funk electronic"),
        ("Upbeat Party Instrumental - Sôi Động", "disco dance upbeat"),
        ("Cheerful Competition - Cạnh Tranh",    "pop cheerful dance"),
        ("Dance Game Groove - Nhịp Điệu",        "dance pop groove"),
        ("Feel-Good Celebration - Hứng Khởi",    "electronic upbeat party"),
    ], "game2")},

    "quay_thuong": {"name": "5. QUAY THƯỞNG", "short": "QUAY THƯỞNG", "color": "#DB2777", "default_volume": 60, "tracks": create_session_tracks([
        ("Lucky Draw Suspense - Hồi Hộp",    "suspense cinematic tension"),
        ("Wheel Spin Build - Vòng Quay",     "dramatic mystery tension"),
        ("Drumroll Anticipation - Trống Hội","drumroll tension build"),
        ("Winner Reveal Fanfare - Công Bố",  "mystery strings dramatic"),
        ("Mystery Prize Reveal - Bí Ẩn",     "orchestral suspense build"),
        ("Grand Prize Celebration - Giải Thưởng", "percussion dramatic epic"),
    ], "quay_thuong")},

    "khai_tiec": {"name": "6. KHAI TIỆC", "short": "KHAI TIỆC", "color": "#C0392B", "default_volume": 75, "tracks": create_session_tracks([
        ("Party Opening Groove - Khai Tiệc","edm dance party"),
        ("Celebration Dance Pop - Bùng Nổ", "disco house party"),
        ("Cheers & Toast Groove - Nâng Ly", "funk celebration groove"),
        ("Dance Floor Energy - Sôi Nổi",    "electronic dance upbeat"),
        ("Festive Disco Funk - Rộn Ràng",   "party house beat"),
        ("YEP Celebration Finale - Đêm Tiệc","energetic electronic party"),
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


def track_relevance_score(title: str, track: Track) -> int:
    """Đếm số relevance_terms khớp trong title. Càng cao càng phù hợp."""
    relevance_terms = track.get("relevance_terms", [])
    if not relevance_terms:
        return 0
    return sum(
        1 for term in relevance_terms
        if _contains_any_term(title, [term])
    )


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
        title, track,
    )


def session_duration_seconds(durations: Iterable[Optional[float]]) -> float:
    return sum(duration or 0 for duration in durations)


def should_advance_track(mode, elapsed, duration) -> bool:
    if mode != "stopped" or elapsed < PLAYBACK_START_GRACE_SECONDS:
        return False
    return duration is not None and elapsed >= duration - PLAYBACK_END_TOLERANCE_SECONDS