"""Saved-login flow and tray lifecycle without a real account or AC command."""

import os
import queue
import socket
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from room_ac_control import secure_state, updates
from room_ac_control.dashboard import App
from room_ac_control.i18n import tr
from room_ac_control.secure_state import SecureState
from room_ac_control.worker import Worker
from tests.ui_smoke import demo_device

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "state.dpapi"
    root = tk.Tk()
    root.withdraw()
    app = App(root, demo=True, state=SecureState(path), enable_tray=False, language="en")
    submissions = []

    def submit(coroutine, callback, operation, on_error=None):
        coroutine.close()
        submissions.append((callback, operation, on_error))

    app.worker.submit = submit
    # The "unofficial" chip sits below the unit picture and its airflow, in both languages.
    for language in ("en", "pt-PT"):
        app.set_language(language)
        root.update()
        hero = app.login_view.hero
        app.login_view.draw_hero()
        images = [hero.bbox(item) for item in hero.find_all() if hero.type(item) == "image"]
        picture = max(images, key=lambda box: box[2] - box[0])  # The unit picture is the widest.
        assert hero.bbox("title")[1] - picture[3] >= 40, (language, picture, hero.bbox("title"))
        assert hero.bbox("unofficial")[1] > hero.bbox("tagline")[3], (language, hero.bbox("unofficial"))
        assert hero.bbox("unofficial")[3] <= int(hero.cget("height")), (language, hero.bbox("unofficial"))
    app.set_language("en")
    assert not app.remember_account.get()
    app.connect()
    assert not app.login_view.loading  # Empty fields do not start a spinner.
    app.sign_in("sample@example.test", "fake-desktop-test-password")
    assert app.login_view.loading and app.login_view.animation.job is not None
    assert app.login_view.surface.itemcget(app.login_view.windows["email"], "state") == "hidden"
    app.sign_in("sample@example.test", "fake-desktop-test-password")
    assert len(submissions) == 1  # Repeated login cannot create a second worker.
    submissions[-1][0]([demo_device()])
    assert not app.login_view.loading and app.login_view.animation.job is None
    assert app.storage.credentials() is None  # default sign-in never saves a password
    app.remember_account.set(True)
    app.sign_in("sample@example.test", "fake-desktop-test-password")
    assert app.storage.credentials() is None  # not stored before successful login
    app.memory.use_account("sample@example.test")
    submissions[-1][0]([demo_device()])
    assert app.storage.credentials() is not None
    # A sign-in saves the session hOn gave it. How the last update went, and a saved sign-in that
    # could not be written or removed, show in one message as the dashboard opens.
    root.deiconify()
    app.worker.controller.api = type("Api", (), {"auth": type("Auth", (), {"session_id": "session-fixture"})})
    updated = "Updated to version 1.2.3."
    unsaved = "Connected, but Windows could not save the encrypted sign-in."
    kept = "Could not remove saved sign-in. Check access to the app's data folder."

    def reconnect(remember=True, writes=True, hide=None):
        app.toast.hide()
        app.panel.pack_forget()
        if hide:
            hide()
        root.update()
        app.remember_account.set(remember)
        app.sign_in("sample@example.test", "fake-desktop-test-password")
        with mock.patch.object(secure_state, "write_protected", secure_state.write_protected if writes else no_space):
            submissions[-1][0]([demo_device()])
        root.update()

    def no_space(*args):
        raise OSError("disk full")

    def shown():
        return app.toast.label.cget("text") if app.toast.label.winfo_ismapped() else ""

    for update, remember, writes, expected in (
        (None, True, True, ""),
        (updated, True, True, updated),
        (None, True, False, unsaved),
        (updated, True, False, updated + "\n" + unsaved),
        (updated, False, False, updated + "\n" + kept),
        (None, False, False, kept),  # The file still holds the sign-in from before.
        (None, False, True, ""),
        (None, False, False, ""),  # Nothing is saved any more, so nothing was left behind.
        (None, True, True, ""),
    ):
        app.update_notice = update
        reconnect(remember, writes)
        assert shown() == expected, (update, remember, writes, shown())
        assert app.update_notice is None and app.sign_in_notice is None  # Said once.
    assert app.storage.session_id() == "session-fixture"
    app.set_language("pt-PT")
    app.update_notice = updated
    reconnect(writes=False)
    assert shown() == "\n".join(tr(root, line) for line in (updated, unsaved)) != updated + "\n" + unsaved
    app.set_language("en")
    # They wait for a window that is minimized, or in the notification area, when sign-in ends.
    for hide in (root.iconify, root.withdraw):
        app.update_notice = updated
        reconnect(hide=hide)
        assert app.update_notice == updated
        root.deiconify()
        root.update()
        assert app.update_notice is None and shown() == updated
    # What a later write settled while the window was hidden is not said any more.
    for remember in (True, False):
        reconnect()
        reconnect(remember, writes=False, hide=root.withdraw)
        app.storage.write()
        root.deiconify()
        root.update()
        assert shown() == "", (remember, shown())
    # An older message's timer does not take a newer message away.
    app.toast.show("Older", 400, seconds=0.2)
    app.toast.hide()
    app.toast.show("Newer", 400)
    root.after(400, root.quit)
    root.mainloop()
    assert shown() == "Newer"
    # A sign-in that ends well drops what an earlier one, never seen, had to say.
    reconnect(writes=False, hide=root.withdraw)
    assert app.sign_in_notice == unsaved
    reconnect()
    root.deiconify()
    root.update()
    assert shown() == ""
    root.withdraw()
    app.worker.controller.api = None
    app.close()

    root = tk.Tk()
    root.withdraw()
    reopened = App(root, demo=True, state=SecureState(path), enable_tray=False, language="en")
    submissions = []
    reopened.worker.submit = submit
    connect, continued = reopened.worker.controller.connect, []

    def recorded(email, password, session_id=""):
        continued.append(session_id)
        return connect(email, password, session_id)

    reopened.worker.controller.connect = recorded
    reopened.auto_sign_in()
    # The saved account continues its hOn session.
    assert continued == ["session-fixture"]
    assert submissions[-1][1] == "login"
    assert reopened.password.get() == ""
    assert reopened.busy
    assert reopened.login_view.loading and reopened.login_view.animation.job is not None
    submissions[-1][2]("test connection failed")
    assert not reopened.login_view.loading and reopened.login_view.animation.job is None
    assert reopened.login_view.surface.itemcget(reopened.login_view.windows["email"], "state") == "normal"
    assert not reopened.busy
    assert "Automatic sign-in failed" in reopened.status.get()
    assert reopened.storage.credentials() is not None
    assert reopened.remember_account.get()  # preserve the original opt-in across auto sign-in

    # Minimize only withdraws after the tray confirms it is available.
    class FakeTray:
        def __init__(self):
            self.events = queue.Queue()
            self.ready = True
            self.shown = False
            self.stopped = False

        def set_state(self, state):
            self.state = state

        def show(self):
            self.shown = True
            return True

        def hide(self):
            self.shown = False

        def close(self):
            self.stopped = True

    class FakeWindow:
        def __init__(self):
            self.current = "iconic"
            self.hidden = False
            self.raised = False

        def state(self):
            return self.current

        def withdraw(self):
            self.hidden = True
            self.current = "withdrawn"

        def deiconify(self):
            self.current = "normal"

        def lift(self):
            self.raised = True

        def focus_force(self):
            pass

        def grab_current(self):
            return None

    real_root = reopened.root
    reopened.root = FakeWindow()
    reopened.tray = FakeTray()
    reopened.minimize_to_tray()
    assert reopened.root.hidden and reopened.tray.shown
    reopened.restore_window()
    assert reopened.root.current == "normal" and reopened.root.raised and not reopened.tray.shown
    reopened.root = real_root
    tray = reopened.tray
    reopened.sign_in("sample@example.test", "fake-desktop-test-password")
    assert reopened.login_view.animation.active
    assert continued[-1] == ""  # A typed password starts a new one.
    reopened.close()
    assert reopened.login_view.animation.closed
    assert reopened.login_view.animation.job is None
    assert tray.stopped
# The first start after an update, as the installed app does it: it signs in by itself and then says
# how the update went. Its files are temporary, and nothing reaches the network.
with tempfile.TemporaryDirectory() as directory:
    submissions = []
    with (
        mock.patch.dict(os.environ, {"LOCALAPPDATA": directory}),
        mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("The network was used.")),
        mock.patch.object(Worker, "submit", lambda worker, *args, **kwargs: submit(*args, **kwargs)),
        mock.patch.object(updates, "install_location", return_value=Path(directory) / "app"),
        mock.patch.object(updates, "finish", return_value=updated),
    ):
        SecureState().save_credentials("sample@example.test", "fake-desktop-test-password", "session-fixture")
        root = tk.Tk()
        app = App(root, enable_tray=False, language="en")
        app.auto_sign_in()
        root.update()
        assert app.status.get() == "Signing in with your saved account…"
        assert submissions[-1][1] == "login"
        submissions[-1][0]([demo_device()])
        root.update()
        assert shown() == updated, shown()
        app.close()
print("Login animation success/failure/close, encrypted auto sign-in and tray lifecycle checks passed offline.")
