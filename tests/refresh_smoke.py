"""Exercise refresh callbacks, retries and UI drafts without network calls."""

import copy
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from room_ac_control.dashboard import App
from room_ac_control.dashboard.layout import equal
from room_ac_control.worker import UNKNOWN_OUTCOME
from tests.ui_smoke import demo_device

root = tk.Tk()
root.withdraw()
app = App(root, demo=True, language="en")
app.connected([demo_device()])
app.staged("tempSel", "26")
app.staged("ecoMode", "0")
app.open_functions()
view = app.functions_view
view.toggle_feature("silentSleepStatus")  # Sleep with Cool: staged with the remembered Cool settings.
new = copy.deepcopy(app.selected)
new.update(room=25.5, target=21, fan="High", power="Off")
new["controls"]["tempSel"]["value"] = 21
new["controls"]["windSpeed"]["value"] = "1"
new["controls"]["healthMode"]["value"] = "1"
app.show_device(new, preserve_edits=True)
root.update_idletasks()
assert app.selected["room"] == 25.5
assert app.selected["power"] == "Off"
assert app.airflow.tone is None
assert app.temp.get() == "26"
assert app.fan.get() == "High"
# Edits made on the dashboard and in All functions both survive the refresh.
assert {key: app.dirty[key] for key in ("tempSel", "ecoMode", "silentSleepStatus")} == {
    "tempSel": "26",
    "ecoMode": "0",
    "silentSleepStatus": "1",
}
assert app.current("healthMode") == "1"
assert view.window.winfo_exists()
view.close()

# Replace submission with an offline recorder. Close coroutines to avoid leaks.
submissions = []


def submit(coroutine, callback, operation, on_error=None):
    coroutine.close()
    submissions.append((callback, operation, on_error))


app.worker.submit = submit
app.demo = False
app.auto_refresh()
assert app.auto_inflight
assert not app.busy
assert len(submissions) == 1
assert submissions[-1][1] == "auto-refresh"
app.auto_refresh()
assert len(submissions) == 1  # no overlapping refresh
app.busy = True  # a foreground command has begun while status is in flight
submissions[0][0](new)
assert app.busy  # background results cannot enable controls during a command
app.busy = False

# Cloud messages are coalesced into one scheduled refresh, including during edits.
app.worker.changes.put(new["id"])
app.worker.changes.put(new["id"])
app.poll()
assert app.auto_job is not None
assert app.auto_pending
assert app.dirty["tempSel"] == "26"

app.auto_refresh()
submissions[-1][2]("offline")
assert not app.auto_inflight
assert "Retrying automatically" in app.connection.get()
assert app.auto_job is not None

# Results from a previous device/session must not restore its stale state.
app.auto_refresh()
old_callback = submissions[-1][0]
app.reset_auto()
newer = copy.deepcopy(new)
newer["room"] = 30
app.show_device(newer, preserve_edits=True)
old_callback(new)
assert app.selected["room"] == 30

# An accepted fan selection survives old refresh callbacks and delayed cloud
# reports. It is separate from an unsent draft and never automatically resent.
newer["fan"] = "Auto"
newer["controls"]["windSpeed"]["value"] = 5
app.show_device(newer)
app.auto_refresh()
stale = submissions[-1][0]
app.staged("windSpeed", "3.0")
assert app.fan.get() == "Low"
app.action("apply")
submissions[-1][0]("Accepted offline")
assert app.fan.get() == "Low" and app.pending_changes == {"windSpeed": "3.0"}
assert not app.dirty and not app.apply_button.enabled
stale(newer)
assert app.fan.get() == "Low"
waiting = copy.deepcopy(newer)
waiting["pending_changes"] = {"windSpeed": "3"}
app.show_device(waiting, preserve_edits=True)
assert app.fan.get() == "Low" and app.selected["fan"] == "Auto"
app.open_functions()
assert app.current("windSpeed") == "3"
app.functions_view.close()
app.staged("windSpeed", "5")
assert app.dirty == {"windSpeed": "5"}  # The user can explicitly replace the pending request.
app.dirty = {}
confirmed = copy.deepcopy(newer)
confirmed.update(fan="Low")
confirmed["controls"]["windSpeed"]["value"] = 3
app.show_device(confirmed, preserve_edits=True)
assert app.fan.get() == "Low" and not app.pending_changes
expired = copy.deepcopy(newer)
expired["confirmation_expired"] = True
app.show_device(expired, preserve_edits=True)
assert app.fan.get() == "Auto" and "not confirmed" in app.status.get()

# A failing result callback is reported, and the app keeps handling later results.
# Tk runs the poll here, as in the real app, so the failure reaches Tk's error hook.
import time

app.reset_auto()
handled = []


def broken(value):
    raise KeyError("an unexpected cloud field")


def pump(until, seconds=3):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        root.update()
        time.sleep(0.01)


app.worker.results.put((broken, "value", None, "refresh"))
pump(lambda: "interface action failed" in app.status.get())
assert "interface action failed" in app.status.get()
app.worker.results.put((handled.append, "later", None, "refresh"))
pump(lambda: handled)
assert handled == ["later"]

# A background load delivers its error to its own handler, shows no error dialog and
# does not unlock the controls while a command is in flight.
app.busy = True
app.worker.results.put((handled.append, None, "History unavailable", "routine-history"))
app.worker.results.put((handled.append, "rows", None, "schedule-list"))
pump(lambda: len(handled) == 3)
assert handled == ["later", "History unavailable", "rows"]
assert app.busy
app.busy = False

# A command discards the result of an automatic refresh still in flight, so when the command
# fails it must schedule the next refresh itself; otherwise the status stops updating.
app.reset_auto()
app.auto_refresh()
in_flight = submissions[-1]
assert in_flight[1] == "auto-refresh" and app.auto_job is None
with patch.object(messagebox, "showerror") as error_box:
    app.action("apply", {"ecoMode": "1"})
    command = submissions[-1]
    assert command[1] == "command"
    in_flight[0](new)  # The refresh answers first, but its result is now stale.
    assert app.auto_job is None
    app.set_busy(False)  # As the app does for a command's result.
    command[2]("Could not reach the cloud service. Check internet access and try again." + UNKNOWN_OUTCOME)
assert error_box.called
assert app.auto_job is not None, "Automatic refresh stopped after a failed command"
app.reset_auto()

# Turbo runs alone, as in hOn 2.32.11: the dashboard stages the switches it ends.
turbo = demo_device()
for key, label, value in (("rapidMode", "Turbo / rapid mode", "0"), ("muteStatus", "Silent mode", "1")):
    turbo["controls"][key] = {
        "key": key,
        "label": label,
        "kind": "enum",
        "value": value,
        "reported": True,
        "options": {"Off": "0", "On": "1"},
    }
turbo["controls"]["silentSleepStatus"]["value"] = "1"
app.show_device(turbo)
app.staged("rapidMode", "1")
assert app.dirty == {"rapidMode": "1", "muteStatus": "0", "silentSleepStatus": "0"}, app.dirty
assert app.status.get() == "Turbo turns off Silent mode and Sleep."
app.staged("rapidMode", "0")  # Changing one's mind undoes what Turbo turned off.
assert app.dirty == {} and app.status.get() == "No pending changes.", app.dirty
reported_fan = turbo["controls"]["windSpeed"]["value"]
fan = next(value for value in turbo["fans"].values() if not equal(value, reported_fan))
app.staged("rapidMode", "1")
app.staged("windSpeed", fan)
assert "rapidMode" not in app.dirty and app.dirty["windSpeed"] == fan, app.dirty  # Back to the reported Off.
assert app.status.get() == "Choosing a fan speed turns off Turbo."
app.discard()

running = copy.deepcopy(turbo)
running["controls"]["rapidMode"]["value"] = "1"
running["controls"]["muteStatus"]["value"] = "0"
running["controls"]["silentSleepStatus"]["value"] = "0"
app.show_device(running)
app.staged("windSpeed", reported_fan)  # The fan speed already set does not end Turbo.
assert app.dirty == {}, app.dirty
app.memory.mode_values = lambda device, patch: {**patch, "windSpeed": fan, "tempSel": "24"}
app.pick_mode({"value": {"machMode": "1"}})  # A mode's remembered fan speed does not end Turbo.
assert "rapidMode" not in app.dirty and app.dirty["windSpeed"] == fan, app.dirty
app.discard()
app.toggle_sleep()  # Sleep, staged with the mode's remembered settings, says why Turbo is off.
assert app.dirty["rapidMode"] == "0" and app.dirty["silentSleepStatus"] == "1", app.dirty
assert app.status.get() == "Sleep turns off Turbo."
app.toggle_sleep()
assert "rapidMode" not in app.dirty and "silentSleepStatus" not in app.dirty, app.dirty
app.discard()

app.close()
print(
    "Automatic refresh, edit preservation, event coalescing, retry, stale-result and failed-callback recovery checks passed."
)
