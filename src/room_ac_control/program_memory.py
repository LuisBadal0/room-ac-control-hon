"""Restore only supported parameters, keeping each mode/preset independent."""

import hashlib

from .controller import code, function_group
from .diagnostics import diagnostics

EXCLUDED = {"onOffStatus", "selfCleaningStatus", "selfCleaning56Status"}


def normalized(value):
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


LAST_MODE = "last-mode"  # The profile holding the mode (and Night) used last on an AC.


def mode_identity(snapshot, changes=None):
    """The mode code and whether Night is on, after `changes`; Night counts only in Cool and Heat."""
    changes = changes or {}
    modes = snapshot.get("modes", {})
    spec = snapshot.get("controls", {}).get("machMode", {})
    current = (
        spec.get("value")
        if spec.get("reported")
        else next((v for label, v in modes.items() if label == snapshot.get("mode")), None)
    )
    mode = code(changes.get("machMode", current))
    sleep = snapshot.get("controls", {}).get("silentSleepStatus", {})
    night = code(changes.get("silentSleepStatus", sleep.get("value") if sleep.get("reported") else 0))
    return mode, mode in {"1", "4"} and night == "1"


def mode_key(snapshot, changes=None):
    mode, night = mode_identity(snapshot, changes)
    return f"mode:{mode}:night:{int(night)}"


def supported(spec, value):
    if spec["kind"] == "enum":
        return normalized(value) in set(spec["options"].values())
    try:
        value = float(value)
        ticks = (value - spec["min"]) / spec["step"]
        return spec["min"] <= value <= spec["max"] and abs(ticks - round(ticks)) < 1e-6
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return False


class ProgramMemory:
    def __init__(self, state, history=None):
        self.state = state
        self.history = history  # RoomHistory, or None when readings are not kept.
        self.account = ""
        self.save_error = False

    def save(self, device, program, values):
        try:
            self.state.save_profile(self.account, device, program, values)
            self.save_error = False
        except OSError as error:
            diagnostics.record("state_save_failed", error)
            self.save_error = True

    def save_session(self, email, session_id):
        """Keep the hOn session a password started, if this account is remembered."""
        try:
            self.state.save_session(email, session_id)
        except OSError as error:
            diagnostics.record("credential_save_failed", error)

    def sign_in_pause(self):
        return self.state.sign_in_pause()

    def save_sign_in_pause(self, seconds):
        try:
            self.state.save_sign_in_pause(seconds)
        except OSError as error:
            diagnostics.record("state_save_failed", error)

    def record_reading(self, snapshot):
        """Keep the room temperature for the history chart, at most every ten minutes."""
        if self.history is None:
            return
        try:
            self.history.record(self.account, snapshot.get("id"), snapshot)
        except OSError as error:
            diagnostics.record("history_save_failed", error)

    def readings(self, device_id, hours):
        return [] if self.history is None else self.history.readings(self.account, device_id, hours)

    def use_account(self, email):
        self.account = hashlib.sha256(email.strip().casefold().encode()).hexdigest()

    def remember_mode(self, snapshot, explicit=None):
        if snapshot.get("power") != "On" and not explicit:
            return
        running = snapshot.get("power") == "On"
        # An off AC's reported values are not settings it ran with: keep only what was sent.
        values = {
            key: normalized(spec["value"])
            for key, spec in snapshot.get("controls", {}).items()
            if running
            and key not in EXCLUDED
            and spec.get("reported")
            and function_group(key, label=spec["label"]) != "maintenance"
        }
        values.update(
            {
                key: normalized(value)
                for key, value in (explicit or {}).items()
                if key not in EXCLUDED and function_group(key) != "maintenance"
            }
        )
        self.save(snapshot["id"], mode_key(snapshot, explicit), values)
        if not running and "machMode" not in (explicit or {}):
            return  # A switch such as self-clean sent while off does not choose a mode.
        mode, night = mode_identity(snapshot, explicit)
        controls = snapshot.get("controls", {})
        if "machMode" in controls and supported(controls["machMode"], mode):
            # Both keys every time: the saved profile is merged, so an old Night must be overwritten.
            last = {"machMode": mode}
            if "silentSleepStatus" in controls:
                last["silentSleepStatus"] = str(int(night))
            self.save(snapshot["id"], LAST_MODE, last)

    def last_mode(self, snapshot):
        """The mode (and Night) last used on this AC while it is off, to turn it on in; else {}.

        The AC may report another mode once it is off, so the one it last ran in is kept here."""
        if snapshot.get("power") == "On":
            return {}
        controls = snapshot.get("controls", {})
        saved = self.state.profile(self.account, snapshot.get("id"), LAST_MODE)
        last = {key: value for key, value in saved.items() if key in controls and supported(controls[key], value)}
        if "machMode" not in last:
            return {}
        if code(last["machMode"]) not in {"1", "4"}:
            last.pop("silentSleepStatus", None)  # Night is only part of Cool and Heat.
        return last

    def mode_values(self, snapshot, patch):
        """The remembered settings of the mode in `patch`, or, when it names no mode, of the mode the
        AC runs in: the reported one while it is on, the one last used while it is off."""
        if "machMode" not in patch:
            patch = {**self.last_mode(snapshot), **patch}
        values = self.state.profile(self.account, snapshot["id"], mode_key(snapshot, patch))
        controls = snapshot.get("controls", {})
        restored = {
            key: value
            for key, value in values.items()
            if key not in EXCLUDED
            and key in controls
            and function_group(key, label=controls[key]["label"]) != "maintenance"
            and supported(controls[key], value)
        }
        restored.update(patch)  # The selected mode/night identity always wins.
        return restored

    def top_presets(self, device_id):
        """Preset keys chosen to show first for this account and AC, or None for the defaults."""
        return self.state.top_presets(self.account, device_id)

    def save_top_presets(self, device_id, keys):
        try:
            self.state.save_top_presets(self.account, device_id, keys)
            self.save_error = False
        except OSError as error:
            diagnostics.record("state_save_failed", error)
            self.save_error = True

    def routine_runs(self, device_id):
        """When each maintenance routine last ran on this AC, as {routine: aware datetime}."""
        from .routine_history import parse_time

        runs = {
            routine: parse_time(value) for routine, value in self.state.routine_runs(self.account, device_id).items()
        }
        return {routine: when for routine, when in runs.items() if when is not None}

    def record_routine_runs(self, device_id, runs):
        """Keep newly seen routine runs ({routine: aware datetime}); a failed write is only reported."""
        try:
            self.state.record_routine_runs(self.account, device_id, runs)
            self.save_error = False
        except OSError as error:
            diagnostics.record("state_save_failed", error)
            self.save_error = True

    def set_routine_run(self, device_id, routine, when):
        """Keep a last run the person entered; a failed write is only reported."""
        try:
            self.state.set_routine_run(self.account, device_id, routine, when)
            self.save_error = False
        except OSError as error:
            diagnostics.record("state_save_failed", error)
            self.save_error = True

    def remember_function(self, device_id, command, category, values):
        self.save(
            device_id,
            f"function:{command}:{category}",
            {key: normalized(value) for key, value in values.items() if key != "onOffStatus"},
        )

    def function_values(self, device_id, command, form):
        values = self.state.profile(self.account, device_id, f"function:{command}:{form['category']}")
        specs = {spec["key"]: spec for spec in form["parameters"]}
        return {key: value for key, value in values.items() if key in specs and supported(specs[key], value)}
