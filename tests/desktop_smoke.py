"""Saved-login flow and tray lifecycle without a real account or AC command."""

import queue
import sys
import tempfile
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
    app.storage.save_credentials("sample@example.test", "fake-desktop-test-password", "session-fixture")
    # The app says when it connected with the other sign-in than the chosen one, and the saved
    # session outlives a start with the older one. The message shows as the dashboard opens.
    root.deiconify()
    root.update()
    for chosen, session, notice in (
        (False, "session-fixture", "because the older one failed"),
        (True, "session-fixture", ""),
        (True, "", "because the new one could not be reached"),
        (False, "", ""),
    ):
        app.current_sign_in = chosen
        app.toast.hide()
        app.panel.pack_forget()
        root.update()
        app.worker.controller.api = type("Api", (), {"auth": type("Auth", (), {"session_id": session})})
        app.sign_in("sample@example.test", "fake-desktop-test-password")
        submissions[-1][0]([demo_device()])
        assert notice in app.status.get() and bool(notice) == ("because" in app.status.get()), app.status.get()
        root.update()
        assert bool(app.toast.label.winfo_ismapped()) == bool(notice), (chosen, session)
        assert app.storage.session_id() == "session-fixture"
    root.withdraw()
    app.worker.controller.api = None
    app.current_sign_in = app.storage.current_sign_in()
    # Settings › Sign-in chooses the new one for the next start.
    app.open_settings()
    root.update()
    panel = app.settings_panel
    assert "Use hOn's new sign-in" in panel.texts(), panel.texts()
    box = next(box for box, action in panel.regions if action == panel.toggle_sign_in)
    panel.click(type("Click", (), {"x": (box[0] + box[2]) / 2, "y": (box[1] + box[3]) / 2})())
    assert app.current_sign_in is True and app.storage.current_sign_in() is True
    panel.close()
    app.close()

    root = tk.Tk()
    root.withdraw()
    reopened = App(root, demo=True, state=SecureState(path), enable_tray=False, language="en")
    submissions = []
    reopened.worker.submit = submit
    connect, continued = reopened.worker.controller.connect, []

    def recorded(email, password, session_id="", current_first=False):
        continued.append((session_id, current_first))
        return connect(email, password, session_id, current_first)

    reopened.worker.controller.connect = recorded
    reopened.auto_sign_in()
    # The saved account continues its hOn session, with the sign-in chosen before the restart.
    assert continued == [("session-fixture", True)]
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
    assert continued[-1] == ("", True)  # A typed password starts a new one, the same way.
    reopened.close()
    assert reopened.login_view.animation.closed
    assert reopened.login_view.animation.job is None
    assert tray.stopped
print("Login animation success/failure/close, encrypted auto sign-in and tray lifecycle checks passed offline.")
