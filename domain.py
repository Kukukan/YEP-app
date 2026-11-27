"""Session configuration and business rules for the music controller."""

from typing import Dict, List, Tuple, TypedDict


class Track(TypedDict):
    title: str
    dur: str
    min_dur: int
    max_dur: int
    fallback_max_dur: int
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


def create_session_tracks(entries: List[Tuple[str, str]]) -> List[Track]:
    return [
        {
            "title": title,
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "query": query,
        }
        for title, query in entries
    ]


SESSIONS: Dict[str, Session] = {
    "khai_mac": {"name": "1. KHAI MẠC", "short": "KHAI MẠC", "color": "#1A5276", "default_volume": 30, "tracks": create_session_tracks([
        ("Piano Nhẹ - Khai Mạc", "soft piano background music 3 minutes no copyright"),
        ("Corporate Piano - Trang Trọng", "corporate piano background music 3 minutes no copyright"),
        ("Emotional Piano - Cảm Xúc", "emotional piano 4 minutes background music no copyright"),
        ("Elegant Presentation - Sang", "elegant presentation background music 3 minutes no copyright"),
        ("Gentle Piano - Nhẹ Nhàng", "gentle piano instrumental background music 4 minutes no copyright"),
        ("Inspirational Piano - Dẫn Lối", "inspirational piano background music 4 minutes no copyright"),
    ])},
    "trao_thuong": {"name": "2. TRAO THƯỞNG", "short": "TRAO THƯỞNG", "color": "#B7950B", "default_volume": 55, "tracks": create_session_tracks([
        ("Epic Vinh Danh - Trao Thưởng", "epic award ceremony music 3 minutes no copyright"),
        ("Victory - Chiến Thắng", "victory winner music 3 minutes no copyright"),
        ("Epic Inspiring - Hào Hùng", "epic inspiring music 4 minutes no copyright"),
        ("Celebration Success - Thành Công", "celebration success music 3 minutes no copyright"),
        ("Cinematic Award - Vinh Quang", "cinematic award background music 4 minutes no copyright"),
        ("Uplifting Orchestra - Tự Hào", "uplifting orchestral celebration music 4 minutes no copyright"),
    ])},
    "game1": {"name": "3. GAME 1", "short": "GAME 1", "color": "#7C3AED", "default_volume": 60, "tracks": create_session_tracks([
        ("Gameshow Quiz - Sôi Động", "gameshow quiz music 3 minutes no copyright"),
        ("Fun Game - Vui Nhộn", "fun game background music 3 minutes no copyright"),
        ("Quiz Countdown - Căng Thẳng", "quiz countdown background music 3 minutes no copyright"),
        ("Energetic Game Show", "energetic game show music 4 minutes no copyright"),
        ("Upbeat Competition - Thi Đấu", "upbeat competition instrumental 4 minutes no copyright"),
        ("Exciting Game - Hào Hứng", "exciting game background music 4 minutes no copyright"),
    ])},
    "game2": {"name": "4. GAME 2", "short": "GAME 2", "color": "#0E7490", "default_volume": 60, "tracks": create_session_tracks([
        ("Party Fun - Vui Vẻ", "party fun background music 3 minutes no copyright"),
        ("Guess The Song - Đoán Nhạc", "guess the song party music 3 minutes no copyright"),
        ("Upbeat Party - Nhộn Nhịp", "upbeat party music 4 minutes no copyright"),
        ("Happy Game - Hào Hứng", "happy game party music 3 minutes no copyright"),
        ("Dance Party - Sôi Nổi", "fun dance party instrumental 4 minutes no copyright"),
        ("Feel Good - Rộn Ràng", "feel good upbeat background music 4 minutes no copyright"),
    ])},
    "quay_thuong": {"name": "5. QUAY THƯỞNG", "short": "QUAY THƯỞNG", "color": "#DB2777", "default_volume": 60, "tracks": create_session_tracks([
        ("Lucky Draw - Hồi Hộp", "lucky draw suspense music 3 minutes no copyright"),
        ("Wheel Spin - Vòng Quay", "wheel spin suspense background music 3 minutes no copyright"),
        ("Drum Roll - Trống Hồi Hộp", "drum roll suspense music 3 minutes no copyright"),
        ("Winner Celebration - Vỡ Òa", "winner celebration music 3 minutes no copyright"),
        ("Mystery Reveal - Bí Ẩn", "mystery reveal suspense music 4 minutes no copyright"),
        ("Grand Prize - Giải Thưởng", "grand prize award suspense music 4 minutes no copyright"),
    ])},
    "khai_tiec": {"name": "6. KHAI TIỆC", "short": "KHAI TIỆC", "color": "#C0392B", "default_volume": 75, "tracks": create_session_tracks([
        ("Countdown Party - Đếm Ngược", "party countdown music 3 minutes no copyright"),
        ("EDM Celebration - Sôi Động", "edm party celebration music 4 minutes no copyright"),
        ("Cheers Toast - Nâng Ly", "cheers toast celebration music 3 minutes no copyright"),
        ("Happy Party - Vui Vẻ", "happy upbeat party music 3 minutes no copyright"),
        ("Dance Floor - Bùng Nổ", "dance floor party music 4 minutes no copyright"),
        ("Celebration Night - Khai Tiệc", "celebration night instrumental 4 minutes no copyright"),
    ])},
}


def select_video_in_duration_range(entries, min_duration, max_duration):
    for entry in entries:
        if not isinstance(entry, dict):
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


def session_duration_seconds(durations) -> float:
    return sum(duration or 0 for duration in durations)


def should_advance_track(mode, elapsed, duration) -> bool:
    if mode != "stopped" or elapsed < PLAYBACK_START_GRACE_SECONDS:
        return False
    return duration is not None and elapsed >= duration - PLAYBACK_END_TOLERANCE_SECONDS
