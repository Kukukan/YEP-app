"""Session configuration and business rules for the music controller."""

from typing import Dict, List, Tuple, TypedDict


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
    "lyrics",
    "official video",
    "official music video",
    "countdown",
    "sad",
    "crying",
    "cute",
    "vlog",
    "meditation",
    "coffee time",
    "sleep",
    "squid game",
    "jump rope",
    "freeze dance",
    "timer",
    "steps",
    "trọng hiếu",
    "family song",
    "madonna",
    "tabata",
    "football",
    "soccer",
    "bayern",
    "real madrid",
    "analysis",
    "secret agent",
    "movie soundtrack",
    "sound effect",
    "motivational video",
    "life changing",
    "workout",
    "beach",
    "relaxing music",
    "wedding",
    "party game",
    "parody",
    "meme",
    "prank",
    "comedy music",
    "explicit",
    "uncensored",
]

SESSION_RELEVANCE_TERMS = {
    "khai_mac": [
        "welcome", "opening", "ceremony", "corporate", "piano", "strings",
        "inspiring", "inspirational", "hopeful", "positive", "elegant",
        "jazz", "ambient", "acoustic", "classical",
    ],
    "trao_thuong": [
        "award", "awards", "winner", "winning", "victory", "recognition",
        "success", "achievement", "triumph", "fanfare", "orchestra",
        "orchestral", "ceremony", "champion",
    ],
    "game1": [
        "quiz", "trivia", "game show", "challenge", "competition",
        "contest", "showdown",
    ],
    "game2": [
        "team", "party", "groove", "funk", "challenge", "game",
        "playful", "cheerful", "celebration", "dance", "feel good",
        "festive",
    ],
    "quay_thuong": [
        "lucky draw", "prize", "wheel", "winner", "reveal", "suspense",
        "anticipation", "drumroll", "fanfare", "mystery", "grand prize",
        "tension",
    ],
    "khai_tiec": [
        "party", "celebration", "toast", "cheers", "dance", "disco",
        "funk", "groove", "festive", "year end", "yep",
        "celebratory", "dance floor",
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
        ("Welcome Piano - Chào Mừng", "elegant warm welcome corporate event background piano instrumental royalty free 4 minutes no vocals"),
        ("Uplifting Strings - Trang Trọng", "uplifting corporate opening ceremony piano strings instrumental royalty free no vocals"),
        ("Positive Piano - Khởi Đầu Mới", "hopeful positive piano event background instrumental royalty free no vocals"),
        ("Elegant Jazz - Đón Khách", "polished soft jazz lounge corporate event background instrumental piano no vocals royalty free"),
        ("Inspirational Piano - Truyền Cảm Hứng", "inspiring gentle piano corporate event instrumental no vocals royalty free"),
        ("Cinematic Welcome - Khai Mạc", "cinematic uplifting opening ceremony instrumental piano strings royalty free"),
    ], "khai_mac")},
    "trao_thuong": {"name": "2. TRAO THƯỞNG", "short": "TRAO THƯỞNG", "color": "#B7950B", "default_volume": 55, "tracks": create_session_tracks([
        ("Award Fanfare - Vinh Danh", "elegant award ceremony fanfare orchestral winner entrance instrumental royalty free no vocals"),
        ("Triumphant Victory - Chiến Thắng", "triumphant victory celebration orchestral instrumental royalty free no vocals"),
        ("Recognition Orchestra - Ghi Nhận", "inspiring recognition awards ceremony background orchestral instrumental royalty free"),
        ("Uplifting Success - Thành Công", "uplifting success celebration instrumental corporate awards no vocals royalty free"),
        ("Cinematic Awards - Vinh Quang", "cinematic awards presentation strings brass instrumental royalty free no vocals"),
        ("Grand Achievement - Tự Hào", "grand achievement celebration orchestral fanfare instrumental royalty free"),
    ], "trao_thuong")},
    "game1": {"name": "3. GAME 1", "short": "GAME 1", "color": "#7C3AED", "default_volume": 60, "tracks": create_session_tracks([
        ("Quiz Show Groove - Đố Vui", "clean energetic quiz show game background instrumental royalty free no vocals"),
        ("Fast Trivia Challenge - Thử Thách", "upbeat fast paced trivia game show music instrumental royalty free"),
        ("Game Show Tension - Kịch Tính", "playful game show suspense build instrumental no timer voice royalty free"),
        ("Competition Energy - Thi Đấu", "high energy team competition instrumental clean drums brass royalty free"),
        ("Team Challenge Beat - Đồng Đội", "upbeat team challenge game show instrumental no vocals royalty free"),
        ("Quiz Finale - Bứt Phá", "exciting quiz round finale game show instrumental clean royalty free"),
    ], "game1")},
    "game2": {"name": "4. GAME 2", "short": "GAME 2", "color": "#0E7490", "default_volume": 60, "tracks": create_session_tracks([
        ("Team Party Groove - Kết Nối", "upbeat team party challenge funky instrumental clean royalty free no vocals"),
        ("Playful Funk Challenge - Vui Nhộn", "playful sophisticated funk game background music instrumental royalty free"),
        ("Upbeat Party Instrumental - Sôi Động", "lively upbeat party groove instrumental clean corporate event royalty free"),
        ("Cheerful Competition - Cạnh Tranh", "cheerful team competition game instrumental brass percussion no vocals royalty free"),
        ("Dance Game Groove - Nhịp Điệu", "energetic dance game instrumental funky pop clean royalty free no vocals"),
        ("Feel-Good Celebration - Hứng Khởi", "feel good celebration upbeat instrumental party background royalty free"),
    ], "game2")},
    "quay_thuong": {"name": "5. QUAY THƯỞNG", "short": "QUAY THƯỞNG", "color": "#DB2777", "default_volume": 60, "tracks": create_session_tracks([
        ("Lucky Draw Suspense - Hồi Hộp", "lucky draw suspense rising orchestral instrumental royalty free no vocals"),
        ("Wheel Spin Build - Vòng Quay", "wheel spin prize draw anticipation rhythmic suspense instrumental royalty free"),
        ("Drumroll Anticipation - Trống Hội", "drumroll anticipation prize ceremony percussion instrumental royalty free"),
        ("Winner Reveal Fanfare - Công Bố", "winner reveal fanfare triumphant instrumental no vocals royalty free"),
        ("Mystery Prize Reveal - Bí Ẩn", "mystery prize reveal elegant suspense strings instrumental royalty free"),
        ("Grand Prize Celebration - Giải Thưởng", "grand prize draw ceremony tension build winner fanfare instrumental royalty free"),
    ], "quay_thuong")},
    "khai_tiec": {"name": "6. KHAI TIỆC", "short": "KHAI TIỆC", "color": "#C0392B", "default_volume": 75, "tracks": create_session_tracks([
        ("Party Opening Groove - Khai Tiệc", "elegant upbeat party opening celebration instrumental royalty free no vocals"),
        ("Celebration Dance Pop - Bùng Nổ", "upbeat celebratory dance pop instrumental clean event party royalty free"),
        ("Cheers & Toast Groove - Nâng Ly", "festive cheers toast celebration groove instrumental no vocals royalty free"),
        ("Dance Floor Energy - Sôi Nổi", "polished dance floor energy funky instrumental party background royalty free"),
        ("Festive Disco Funk - Rộn Ràng", "festive disco funk instrumental upbeat corporate celebration royalty free"),
        ("YEP Celebration Finale - Đêm Tiệc", "year end party celebration instrumental uplifting dance music royalty free no vocals"),
    ], "khai_tiec")},
}


def _normalize_track_text(value: str) -> str:
    return " ".join(
        "".join(
            character if character.isalnum() else " "
            for character in value.casefold()
        ).split()
    )


def _contains_any_term(title: str, terms: List[str]) -> bool:
    normalized_title = _normalize_track_text(title)
    normalized_terms = [_normalize_track_text(term) for term in terms]
    return any(term and term in normalized_title for term in normalized_terms)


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
    if _contains_any_term(title, track.get("exclude_terms", [])):
        return False
    relevance_terms = track.get("relevance_terms", [])
    return not relevance_terms or _contains_any_term(title, relevance_terms)


def session_duration_seconds(durations) -> float:
    return sum(duration or 0 for duration in durations)


def should_advance_track(mode, elapsed, duration) -> bool:
    if mode != "stopped" or elapsed < PLAYBACK_START_GRACE_SECONDS:
        return False
    return duration is not None and elapsed >= duration - PLAYBACK_END_TOLERANCE_SECONDS
