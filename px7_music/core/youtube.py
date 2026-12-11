import atexit, threading
from yt_dlp import YoutubeDL

from px7_music import config
from px7_music.utility import clean_title

_ERROR = -1

_lock = threading.Lock()
_ydls: dict[str, YoutubeDL] = {}
_last_stream_error: str | None = None

def _get_ydl(key: str, opts: dict):
    if key not in _ydls:
        _ydls[key] = YoutubeDL(opts)
    return _ydls[key]

def _drop_ydl(key: str) -> None:
    ydl = _ydls.pop(key, None)
    if ydl is not None:
        try:
            ydl.close()
        except Exception:
            ...

def get_last_stream_error() -> str | None:
    return _last_stream_error

def _classify_stream_error(err: Exception) -> str:
    msg = str(err).lower()
    if any(k in msg for k in ("not a bot", "sign in to confirm", "page needs to be reloaded", "429", "too many requests")):
        return "YouTube bot-check or rate-limit hit — try again shortly or use a different network/VPN."
    if any(k in msg for k in ("requested format", "signature", "nsig", "unable to extract")):
        return "Stream format/extractor failed — try updating yt-dlp (pip install -U yt-dlp)."
    if any(k in msg for k in ("unavailable", "private", "not available in your country", "blocked")):
        return "Video unavailable or geo-blocked in your region."
    if any(k in msg for k in ("timed out", "connection", "urlopen", "name or service")):
        return "Network error while resolving stream — check your connection."
    return "Use a VPN / different network if YouTube is geo-blocking or rate-limiting."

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
    global _last_stream_error
    _last_stream_error = None
    clients = (
        ("stream",         config.YTDLP_STREAM_OPTS),
        ("stream_vr",      config.YTDLP_STREAM_VR_OPTS),
        ("stream_android", config.YTDLP_STREAM_ANDROID_OPTS),
    )
    last_err: Exception | None = None

    for key, opts in clients:
        try:
            with _lock:
                ydl = _get_ydl(key, opts)
                info: dict | None = ydl.extract_info(url, download=False)
                stream = info.get("url") if info else None
                if stream:
                    return stream
        except Exception as e:
            last_err = e
            with _lock:
                _drop_ydl(key)

    if last_err is not None:
        _last_stream_error = _classify_stream_error(last_err)
    return None
    

def _extract_playlist(url: str, key: str, opts: dict) -> list[dict] | None | int:
    try:
        with _lock:
            ydl = _get_ydl(key, opts)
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


def fetch_playlist(url: str) -> list[dict] | None | int:
    """
    Fetch all tracks from a YouTube playlist URL.
    Returns None on empty/no entries, -1 on error.
    Skips private/deleted entries silently.
    """
    return _extract_playlist(url, "playlist", config.YTDLP_PLAYLIST_OPTS)


def fetch_radio(v_url: str) -> list[dict] | None | int:
    """
    Fetch YouTube Mix (RD) tracks for a video URL.
    Returns None if unavailable/empty, -1 on error.
    """
    if "v=" not in v_url:
        return None
    v_id = v_url.split("v=", 1)[1].split("&", 1)[0]
    if not v_id:
        return None
    plist_url = f"https://youtube.com/watch?v={v_id}&list=RD{v_id}"
    return _extract_playlist(plist_url, "radio", config.YTDLP_RADIO_OPTS)