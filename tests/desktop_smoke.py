"""Saved-login flow and tray lifecycle without a real account or AC command."""

import queue
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from room_ac_control.dashboard import App
from room_ac_control.secure_state import SecureState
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
    # could not be written or removed, show one after the other as the dashboard opens.
    root.deiconify()
    app.worker.controller.api = type("Api", (), {"auth": type("Auth", (), {"session_id": "session-fixture"})})
    app.NOTICE_MS = 300
    save, forget = app.storage.save_credentials, app.storage.forget_credentials
    updated = "Updated to version 1.2.3."
    unsaved = "Connected, but Windows could not save the encrypted sign-in."
    kept = "Could not remove saved sign-in. Check access to the app's data folder."

    def fails(*args):
        raise OSError("disk full")

    def reconnect(hide=None):
        app.toast.hide()
        app.panel.pack_forget()
        if hide:
            hide()
        root.update()
        app.sign_in("sample@example.test", "fake-desktop-test-password")
        submissions[-1][0]([demo_device()])
        root.update()

    def shown():
        """The messages that appear, in order, until none waits."""
        messages, deadline = [], time.monotonic() + 5
        while time.monotonic() < deadline:
            root.update()
            text = app.toast.label.cget("text") if app.toast.label.winfo_ismapped() else ""
            if text and text not in messages:
                messages.append(text)
            if not app.notices:
                return messages
            time.sleep(0.01)
        raise AssertionError((messages, app.notices))

    for remember, waiting, expected in (
        (True, [], []),
        (True, [updated], [updated]),
        ("fails", [], [unsaved]),
        ("fails", [updated], [updated, unsaved]),
        (False, [updated], [updated, kept]),
    ):
        app.storage.save_credentials = fails if remember == "fails" else save
        app.storage.forget_credentials = fails
        app.remember_account.set(bool(remember))
        app.notices = list(waiting)
        reconnect()
        assert shown() == expected, (remember, waiting)
        assert app.storage.session_id() == "session-fixture"
    app.storage.save_credentials, app.storage.forget_credentials = save, forget
    app.remember_account.set(True)
    # They wait for a window that is minimized, or in the notification area, when sign-in ends.
    for hide in (root.iconify, root.withdraw):
        app.notices = [updated]
        reconnect(hide)
        assert app.notices == [updated]
        root.deiconify()
        assert shown() == [updated]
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
print("Login animation success/failure/close, encrypted auto sign-in and tray lifecycle checks passed offline.")
