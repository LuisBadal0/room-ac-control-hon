"""Language, appearance, the Settings dropdown and update preferences."""

from .. import updates
from ..button_theme import configure_styles
from ..choice_widgets import ChoicePanel
from ..diagnostics import diagnostics
from ..i18n import (
    LANGUAGES,
    broadcast_language,
    tr,
)
from ..theme import (
    ASSETS,
    THEMES,
    C,
    broadcast_theme,
    resolve_theme,
)
from .layout import (
    THEME_CHOICES,
)


class PreferencesMixin:
    def language_menu(self, parent=None):
        parent = parent or self.root
        options = [
            {"label": "System language", "value": "system", "glyph": "globe", "description": "Follow Windows language"}
        ]
        options.extend({"label": label, "value": value, "glyph": "globe"} for value, label in LANGUAGES.items())
        self.language_panel = ChoicePanel(parent, "Language", options, self.i18n.preference, self.set_language)

    def set_language(self, preference):
        self.i18n.set_language(preference)
        broadcast_language(self.root)
        if self.tray:
            try:
                self.update_tray()
            except Exception as error:
                diagnostics.record("tray_language_failed", error)
        try:
            self.storage.save_language(self.i18n.preference)
        except OSError:
            self.status.set("Language changed for this session, but the preference could not be saved.")

    def theme_menu(self, parent=None):
        parent = parent or self.root
        self.theme_panel = ChoicePanel(parent, "Appearance", THEME_CHOICES, self.theme_preference, self.set_theme)

    def set_theme(self, preference):
        self.theme_preference = preference if preference in THEMES else "system"
        self.apply_theme()
        try:
            self.storage.save_theme(self.theme_preference)
        except OSError:
            self.status.set("Appearance changed for this session, but the preference could not be saved.")

    def apply_theme(self):
        """Repaint every open window in place; edits, drafts and dialogs are kept."""
        mode = resolve_theme(self.theme_preference)
        if mode == C.mode:
            return False
        C.use(mode)
        configure_styles(self.root)
        broadcast_theme(self.root)
        return True

    def open_settings(self):
        if self.settings_panel:
            self.settings_panel.close()  # The button toggles the dropdown.
            return
        from ..settings_panel import SettingsPanel

        self.settings_button.set_pressed(True)
        SettingsPanel(self)

    # Signed app updates for the portable build.

    def auto_check_updates(self):
        self.update_job = None
        if self.closing:
            return
        if self.updater.enabled:
            self.updater.check(quiet=True)
        self.update_job = self.root.after(updates.CHECK_EVERY_MS, self.auto_check_updates)

    def set_notifications(self, value):
        self.notifications = bool(value)
        try:
            self.storage.save_notifications(bool(value))
        except OSError:
            self.status.set("Notification setting changed for this session, but the preference could not be saved.")

    def set_current_sign_in(self, value):
        """Choose hOn's current or older sign-in for the next time the app signs in."""
        self.current_sign_in = bool(value)
        try:
            self.storage.save_current_sign_in(bool(value))
        except OSError:
            self.status.set("Sign-in setting changed for this session, but the preference could not be saved.")

    def set_auto_update(self, value):
        self.updater.enabled = bool(value)
        try:
            self.storage.save_auto_update(bool(value))
        except OSError:
            self.status.set("Update setting changed for this session, but the preference could not be saved.")
        if value and self.updater.state in {"idle", "current"}:
            self.updater.check(quiet=True)
        self.updater.notify()

    def updates_changed(self):
        if self.closing:
            return
        waiting = self.updater.release is not None and self.updater.state in {
            "available",
            "downloading",
            "verifying",
            "ready",
            "failed",
        }
        self.settings_button.set_badge(waiting)
        self.update_notice_bar.refresh()

    def finish_update(self):
        """Hand a ready update to its helper and close, once no cloud request is running.

        The person clicked Update; the helper waits for this process to exit. Closing cancels
        whatever the worker is doing, so a command, timer or schedule still with hOn would be
        cut off and its outcome unknown. poll() calls this every 100 ms after it has handled
        every result, and not while show_error's message box about a result is open."""
        if self.closing or self.updater.applied:
            return
        if not self.busy:
            self.set_busy(True)  # The app is restarting: nothing new is edited or sent.
        if not self.worker.idle or not self.worker.results.empty():
            return
        try:
            applied = self.updater.apply(self.update_progress())
        except OSError as error:
            diagnostics.record("update_failed", error)
            self.updater.state, self.updater.error = (
                "failed",
                "Could not start the update helper. Nothing was changed.",
            )
            self.set_busy(False)
            self.updater.notify()
            return
        if applied:
            self.root.after(300, self.close)

    def update_progress(self):
        """Text and colours for the window that shows the update while the app is closed."""
        version = self.updater.release["version"]
        texts = {
            "title": tr(self.root, "Updating Room AC Control"),
            "version": tr(self.root, f"Version {version}"),
            "detail": tr(self.root, "Installing the new version. Room AC Control opens again when it is done."),
            "opening": tr(self.root, "Opening Room AC Control…"),
        }
        colors = {name: getattr(C, name) for name in ("CARD", "EDGE", "TEXT", "MUTED", "TRACK", "BRAND")}
        return texts, colors, ASSETS / "app-icon.png"

    def open_updates(self, parent=None):
        if self.updates_view and self.updates_view.window.winfo_exists():
            self.updates_view.window.lift()
            return
        from ..updates_view import UpdatesView

        UpdatesView(self, parent or self.root)
