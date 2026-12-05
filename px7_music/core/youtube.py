import atexit, threading
from yt_dlp import YoutubeDL

from px7_music import config
from px7_music.utility import clean_title

_ERROR = -1

_lock = threading.Lock()
_ydls: dict[str, YoutubeDL] = {}

def _get_ydl(key: str, opts: dict):
    if key not in _ydls:
        _ydls[key] = YoutubeDL(opts)
    return _ydls[key]

@atexit.register
def _close_ydls():
    for ydl in _ydls.values():
        try:
            ydl.close()
        except Exception:
            ...
    _ydls.clear()

def search(query: str, limit: int) -> list[dict] | None | int:
    """
    Search YouTube and return up to *limit* track dicts.
    Returns None on no results, -1 on error.
    """
    try:
        with _lock:
            ydl = _get_ydl("search", config.YTDLP_SEARCH_OPTS)
            info: dict = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)

            entries: list | None = info.get("entries")
            if not entries:
                return None

            return [
                {
                    "title":     clean_title(v.get("title"), v.get("channel")),
                    "channel":   v.get("channel") or "---",
                    "duration":  v.get("duration"),
                    "video_url": f"https://youtube.com/watch?v={v.get('id')}",
                }
                for v in entries
            ]
    except Exception:
        return _ERROR
    

def get_stream_url(url: str) -> str | None:
    """Return a direct audio stream URL, or None on failure."""
    try:
        with _lock:
            ydl = _get_ydl("stream", config.YTDLP_STREAM_OPTS)
            info: dict = ydl.extract_info(url, download=False)
            return info.get("url")
    except Exception:
        return None
    

def fetch_playlist(url: str) -> list[dict] | None | int:
    """
    Fetch all tracks from a YouTube playlist URL.
    Returns None on empty/no entries, -1 on error.
    Skips private/deleted entries silently.
    """
    try:
        with _lock:
            ydl = _get_ydl("playlist", config.YTDLP_PLAYLIST_OPTS)
            info: dict | None = ydl.extract_info(url, download=False)

            entries: list | None = info.get("entries") if info else None
            if not entries:
                return None

            results: list[dict] = [
                {
                    "title":     clean_title(v.get("title"), v.get("channel")),
                    "channel":   v.get("channel") or v.get("uploader") or "---",
                    "duration":  v.get("duration"),
                    "video_url": f"https://youtube.com/watch?v={v['id']}",
                }
                for v in entries
                if v and v.get("id")
            ]

            return results if results else None
    except Exception:
        return _ERROR