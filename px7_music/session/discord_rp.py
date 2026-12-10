import atexit
import json
import os
import socket
import struct
import threading
import time
import uuid

from   px7_music        import __dsc_cli_id__, __os__
import px7_music.config as config


def _clamp_rpc_str(text: str | None, fallback: str) -> str:
    s = (text or "").strip()
    if not s:
        s = fallback
    if len(s) < 2:
        s = s + " "
    return s[:128]


def _extract_video_id(video_url: str | None) -> str | None:
    if not video_url or "v=" not in video_url:
        return None
    vid = video_url.split("v=", 1)[1].split("&", 1)[0].strip()
    return vid or None


class DiscordRP:
    def __init__(self):
        self.client_id  = __dsc_cli_id__
        self.sock       = None
        self.is_windows = __os__ == "Windows"

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.clear_activity()
        except OSError:
            ...
        finally:
            self.close()

    def _get_all_ipc(self):
        if self.is_windows:
            return [rf"\\?\pipe\discord-ipc-{i}" for i in range(10)]

        xdg = os.environ.get("XDG_RUNTIME_DIR")
        tmp = [
            xdg,
            os.path.join(xdg, "app", "com.discordapp.Discord") if xdg else None,
            os.path.join(xdg, "snap.discord") if xdg else None,
            os.environ.get("TMPDIR"),
            os.environ.get("TMP"),
            os.environ.get("TEMP"),
            "/tmp",
        ]

        paths = []
        for f in filter(None, tmp):
            for i in range(10):
                paths.append(os.path.join(f, f"discord-ipc-{i}"))

        return paths

    def _read(self, num_bytes: int) -> bytes:
        buf = b""
        read = self.sock.read if self.is_windows else self.sock.recv

        while len(buf) < num_bytes:
            chunk = read(num_bytes - len(buf))
            if not chunk:
                raise ConnectionError("Discord IPC connection closed")
            buf += chunk
        return buf

    def _send(self, opcode: int, payload: dict):
        data = json.dumps(payload).encode("utf-8")
        header = struct.pack("<II", opcode, len(data))
        packet = header + data

        if self.is_windows:
            self.sock.write(packet)
            self.sock.flush()
        else:
            self.sock.sendall(packet)

    def _recv(self):
        header = self._read(8)  # 4 header 4 payload
        opcode, length = struct.unpack("<II", header)
        if length == 0:
            return opcode, {}
        body = self._read(length)
        return opcode, json.loads(body.decode("utf-8"))

    def _handshake(self):
        # opcode 0 -> handshake
        self._send(0, {"v": 1, "client_id": self.client_id})
        opcode, response = self._recv()
        if opcode != 1 or response.get("evt") != "READY":
            raise RuntimeError(f"Handshake falied: {response}")

    def connect(self):
        for path in self._get_all_ipc():
            try:
                if self.is_windows:
                    self.sock = open(path, "r+b", buffering=0)
                else:
                    self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    self.sock.settimeout(1.5)
                    self.sock.connect(path)

                self._handshake()
                return
            except (OSError, RuntimeError, ValueError, struct.error):
                if self.sock:
                    try:
                        self.sock.close()
                    except OSError:
                        ...
                    self.sock = None

        raise ConnectionError(
            "Cannot connect to Discord. Please check if the desktop client is running?"
        )

    def set_activity(self, activity: dict | None):
        """None to clear activity"""
        if not self.sock:
            raise ConnectionError("Discord IPC not connected")
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": activity,
            },
            "nonce": str(uuid.uuid4()),
        }
        self._send(1, payload)  # opcode 1 -> Frame
        return self._recv()     # Drain discord's res buffer

    def clear_activity(self):
        if not self.sock:
            return None
        return self.set_activity(None)

    def close(self):
        if self.sock:
            try:
                self._send(2, {})
            except OSError:
                ...
            try:
                self.sock.close()
            except OSError:
                ...
            self.sock = None


class DiscordPresence:
    def __init__(self):
        self._rp     = DiscordRP()
        self._lock   = threading.Lock()
        self._closed = False
        self._atexit_registered = False

    def _dispatch(self, fn) -> None:
        if self._closed or not config.DISCORD_RPC:
            return
        threading.Thread(target=self._run_safe, args=(fn,), daemon=True).start()

    def _run_safe(self, fn) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                fn()
            except (OSError, ConnectionError, RuntimeError, ValueError, struct.error):
                self._rp.close()

    def _ensure_connected(self) -> bool:
        if self._rp.sock is None:
            self._rp.connect()
            if self._rp.sock is not None and not self._atexit_registered:
                atexit.register(self.shutdown)
                self._atexit_registered = True
        return self._rp.sock is not None

    def update_track(self, track: dict, paused: bool = False, pos: float | None = None) -> None:
        if not config.DISCORD_RPC or not track:
            return
        if paused:
            self.clear()
            return

        title    = _clamp_rpc_str(track.get("title"),   "Unknown Track")
        channel  = _clamp_rpc_str(track.get("channel"), "Unknown Artist")
        duration = track.get("duration")

        now = int(time.time())
        elapsed = max(0, int(pos or 0))
        start_ts = now - elapsed
        timestamps = {"start": start_ts}
        if duration and int(duration) > 0:
            timestamps["end"] = start_ts + int(duration)

        activity: dict = {
            "type"       : 2,  # Listening
            "details"    : title,
            "state"      : f"by {channel}"[:128],
            "timestamps" : timestamps,
        }
        vid = _extract_video_id(track.get("video_url"))
        if vid:
            activity["assets"] = {
                "large_image": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            }

        def _send():
            if self._ensure_connected():
                self._rp.set_activity(activity)

        self._dispatch(_send)

    def clear(self) -> None:
        if self._closed or self._rp.sock is None:
            return

        def _do_clear():
            if self._rp.sock is not None:
                self._rp.clear_activity()

        threading.Thread(target=self._run_safe, args=(_do_clear,), daemon=True).start()

    def shutdown(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                if self._rp.sock is not None:
                    self._rp.clear_activity()
            except (OSError, ConnectionError, RuntimeError, ValueError, struct.error):
                ...
            finally:
                self._rp.close()


discord_rpc = DiscordPresence()
