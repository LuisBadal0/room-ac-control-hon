"""Encrypted account and program state, protected by the current Windows user."""

import ctypes
import json
import os
import secrets
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from .diagnostics import diagnostics

# How many presets can be chosen to show first in Everyday use.
TOP_PRESET_LIMIT = 4


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data, decrypt=False):
    if os.name != "nt":
        raise OSError("Encrypted storage requires Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = DataBlob()
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p if decrypt else wintypes.LPCWSTR,
        ctypes.POINTER(DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DataBlob),
    ]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    # UI_FORBIDDEN only; never LOCAL_MACHINE (which would permit other users).
    if not function(
        ctypes.byref(source),
        None if decrypt else "Room AC Control account and programs",
        None,
        None,
        None,
        1,
        ctypes.byref(result),
    ):
        raise OSError("Windows could not decrypt saved data." if decrypt else "Windows could not encrypt saved data.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def write_protected(path, data):
    """Encrypt data for this Windows user and replace the file in one step, so a crash
    or full disk leaves the previous file whole."""
    encrypted = protect(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(encrypted)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class SecureState:
    def __init__(self, path=None, persistent=True):
        self.persistent = persistent
        self.path = (
            Path(path)
            if path
            else Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RoomACControl" / "state.dpapi"
        )
        self.lock = threading.RLock()
        self.data: dict[str, Any] = {"version": 1, "profiles": {}}
        self.load_error = False
        self.dirty = False
        if persistent and self.path.exists():
            try:
                self.data = json.loads(protect(self.path.read_bytes(), decrypt=True).decode("utf-8"))
                if self.data.get("version") != 1 or not isinstance(self.data.get("profiles"), dict):
                    raise ValueError("Unsupported saved state")
                login = self.data.get("login")
                if login is not None and (
                    not isinstance(login, dict) or not all(isinstance(login.get(k), str) for k in ("email", "password"))
                ):
                    raise ValueError("Invalid saved account")
                for devices in self.data["profiles"].values():
                    if not isinstance(devices, dict):
                        raise ValueError("Invalid saved profiles")
                    for programs in devices.values():
                        if not isinstance(programs, dict) or not all(
                            isinstance(values, dict) for values in programs.values()
                        ):
                            raise ValueError("Invalid saved profiles")
            except (OSError, ValueError, UnicodeError, AttributeError, TypeError) as error:
                diagnostics.record("state_load_failed", error)
                self.data = {"version": 1, "profiles": {}}
                self.load_error = True

    def write(self):
        if not self.persistent:
            self.dirty = False
            return
        write_protected(self.path, json.dumps(self.data, ensure_ascii=False).encode("utf-8"))
        self.dirty = False

    def credentials(self):
        with self.lock:
            login = self.data.get("login", {})
            if login.get("email") and login.get("password"):
                return login["email"], login["password"]
        return None

    def session_id(self):
        """The hOn session to continue with the saved account, or "" to sign in again."""
        with self.lock:
            value = self.data.get("login", {}).get("session")
            return value if isinstance(value, str) else ""

    def save_preference(self, key, value):
        """Save one setting; if Windows cannot write it, the previous one stays."""
        with self.lock:
            missing = object()
            previous, dirty = self.data.get(key, missing), self.dirty
            self.data[key], self.dirty = value, True
            try:
                self.write()
            except OSError:
                if previous is missing:
                    self.data.pop(key, None)
                else:
                    self.data[key] = previous
                self.dirty = dirty
                raise

    def language(self):
        with self.lock:
            value = self.data.get("language", "system")
            return value if isinstance(value, str) and value in {"system", "en", "pt-PT"} else "system"

    def save_language(self, value):
        if not isinstance(value, str) or value not in {"system", "en", "pt-PT"}:
            raise ValueError("Unsupported language")
        self.save_preference("language", value)

    def theme(self):
        with self.lock:
            value = self.data.get("theme", "system")
            return value if isinstance(value, str) and value in {"system", "light", "dark"} else "system"

    def save_theme(self, value):
        if not isinstance(value, str) or value not in {"system", "light", "dark"}:
            raise ValueError("Unsupported theme")
        self.save_preference("theme", value)

    def auto_update(self):
        """Whether to look for app updates automatically (on unless turned off)."""
        with self.lock:
            value = self.data.get("auto_update", True)
            return value if isinstance(value, bool) else True

    def save_auto_update(self, value):
        if not isinstance(value, bool):
            raise ValueError("Unsupported update preference")
        self.save_preference("auto_update", value)

    def notifications(self):
        """Whether to show Windows notifications while the app is in the notification area (on unless turned off)."""
        with self.lock:
            value = self.data.get("notifications", True)
            return value if isinstance(value, bool) else True

    def save_notifications(self, value):
        if not isinstance(value, bool):
            raise ValueError("Unsupported notification preference")
        self.save_preference("notifications", value)

    def current_sign_in(self):
        """Whether to sign in the way the current hOn app does first (off unless turned on)."""
        with self.lock:
            value = self.data.get("current_sign_in", False)
            return value if isinstance(value, bool) else False

    def save_current_sign_in(self, value):
        if not isinstance(value, bool):
            raise ValueError("Unsupported sign-in preference")
        self.save_preference("current_sign_in", value)

    def top_presets(self, account, device):
        """The presets chosen to show first for one AC, or None if none were ever chosen."""
        with self.lock:
            accounts = self.data.get("top_presets", {})
            devices = accounts.get(account, {}) if isinstance(accounts, dict) else {}
            keys = devices.get(device) if isinstance(devices, dict) else None
            if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
                return None
            return list(dict.fromkeys(keys))[:TOP_PRESET_LIMIT]

    def save_top_presets(self, account, device, keys):
        keys = list(keys)
        if not all(isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
            raise ValueError("Unsupported top presets")
        if len(keys) > TOP_PRESET_LIMIT:
            raise ValueError(f"Choose at most {TOP_PRESET_LIMIT} top presets")
        # Like preset values, the choice stays for this session if it cannot be written;
        # the next successful write keeps it.
        with self.lock:
            accounts = self.data.get("top_presets")
            if not isinstance(accounts, dict):
                accounts = self.data["top_presets"] = {}
            if not isinstance(accounts.get(account), dict):
                accounts[account] = {}
            accounts[account][device] = keys
            self.dirty = True
            self.write()

    def routine_runs(self, account, device):
        """When each maintenance routine last ran on one AC, as {routine: ISO time}."""
        with self.lock:
            accounts = self.data.get("routine_runs", {})
            devices = accounts.get(account, {}) if isinstance(accounts, dict) else {}
            runs = devices.get(device, {}) if isinstance(devices, dict) else {}
            if not isinstance(runs, dict):
                return {}
            return {key: value for key, value in runs.items() if isinstance(key, str) and isinstance(value, str)}

    def record_routine_runs(self, account, device, runs):
        """Keep the later of the saved and new times for each routine; write only on a change."""
        if not account or not runs:
            return
        from datetime import datetime

        def parsed(value):
            try:
                return datetime.fromisoformat(value)
            except (TypeError, ValueError):
                return None

        with self.lock:
            accounts = self.data.get("routine_runs")
            if not isinstance(accounts, dict):
                accounts = self.data["routine_runs"] = {}
            devices = accounts.get(account)
            if not isinstance(devices, dict):
                devices = accounts[account] = {}
            saved = devices.get(device)
            if not isinstance(saved, dict):
                saved = devices[device] = {}
            for routine, when in runs.items():
                previous = parsed(saved.get(routine))
                if previous is None or (previous.tzinfo is not None) != (when.tzinfo is not None) or when > previous:
                    saved[routine] = when.isoformat()
                    self.dirty = True
            if self.dirty:
                self.write()

    def set_routine_run(self, account, device, routine, when):
        """Replace one routine's last run with a date the person entered (it may be earlier)."""
        if not account:
            return
        with self.lock:
            accounts = self.data.get("routine_runs")
            if not isinstance(accounts, dict):
                accounts = self.data["routine_runs"] = {}
            if not isinstance(accounts.get(account), dict):
                accounts[account] = {}
            if not isinstance(accounts[account].get(device), dict):
                accounts[account][device] = {}
            accounts[account][device][routine] = when.isoformat()
            self.dirty = True
            self.write()

    def save_credentials(self, email, password, session_id=""):
        with self.lock:
            self.data["login"] = {"email": email, "password": password}
            if session_id:
                self.data["login"]["session"] = session_id
            self.dirty = True
            self.write()

    def save_session(self, email, session_id):
        """Replace the saved account's hOn session; nothing is saved for another account."""
        with self.lock:
            login = self.data.get("login")
            if login and login.get("email") == email:
                login["session"] = session_id
                self.dirty = True
                self.write()

    def sign_in_pause(self):
        """Seconds left of the pause hOn asked for before another sign-in."""
        with self.lock:
            until = self.data.get("sign_in_pause", 0)
            valid = isinstance(until, int | float) and not isinstance(until, bool)
            return max(0, until - time.time()) if valid else 0

    def save_sign_in_pause(self, seconds):
        self.save_preference("sign_in_pause", time.time() + seconds)

    def forget_credentials(self):
        with self.lock:
            self.data.pop("login", None)
            self.dirty = True
            self.write()

    def profile(self, account, device, program):
        with self.lock:
            return dict(self.data["profiles"].get(account, {}).get(device, {}).get(program, {}))

    def save_profile(self, account, device, program, values):
        if not account or not values:
            return
        with self.lock:
            programs = self.data["profiles"].setdefault(account, {}).setdefault(device, {})
            merged = dict(programs.get(program, {}))
            merged.update(values)
            if programs.get(program) != merged:
                programs[program] = merged
                self.dirty = True
            if self.dirty:
                self.write()
