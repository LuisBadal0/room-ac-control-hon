"""Actual Windows DPAPI and per-program state checks using disposable test data."""

import copy
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pyhon.commands import HonCommand
from pyhon.exceptions import ApiError

from room_ac_control.controller import Controller, describe
from room_ac_control.program_memory import ProgramMemory
from room_ac_control.secure_state import SecureState
from tests.test_controller import make_device


@unittest.skipUnless(os.name == "nt", "Windows DPAPI required")
class EncryptionTests(unittest.TestCase):
    def test_encrypted_restart_and_forget_preserves_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.dpapi"
            store = SecureState(path)
            store.save_credentials("sample@example.test", "fake-password-for-encryption-test")
            store.save_profile("account", "unit", "mode:1:night:0", {"tempSel": "25"})
            blob = path.read_bytes()
            self.assertTrue(b"fake-password-for-encryption-test" not in blob)
            self.assertTrue(b"sample@example.test" not in blob)
            reopened = SecureState(path)
            self.assertEqual(reopened.credentials(), store.credentials())
            self.assertEqual(reopened.profile("account", "unit", "mode:1:night:0"), {"tempSel": "25"})
            reopened.forget_credentials()
            self.assertIsNone(SecureState(path).credentials())
            self.assertEqual(SecureState(path).profile("account", "unit", "mode:1:night:0"), {"tempSel": "25"})
            self.assertEqual([p.name for p in Path(directory).iterdir()], ["state.dpapi"])

    def test_corrupt_ciphertext_never_falls_back_to_plaintext(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.dpapi"
            store = SecureState(path)
            store.save_credentials("sample@example.test", "dummy-test-value")
            blob = bytearray(path.read_bytes())
            blob[len(blob) // 2] ^= 1
            path.write_bytes(blob)
            reopened = SecureState(path)
            self.assertTrue(reopened.load_error)
            self.assertIsNone(reopened.credentials())
            self.assertTrue(reopened.login_on_disk)  # It cannot be read, so it may hold one.

    def test_knows_whether_the_file_holds_a_sign_in(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.dpapi"
            store = SecureState(path)
            self.assertFalse(store.login_on_disk)
            with mock.patch("room_ac_control.secure_state.write_protected", side_effect=OSError("disk full")):
                self.assertRaises(OSError, store.save_credentials, "sample@example.test", "dummy-test-value")
            self.assertFalse(store.login_on_disk)
            store.save_credentials("sample@example.test", "dummy-test-value")
            self.assertTrue(store.login_on_disk)
            self.assertTrue(SecureState(path).login_on_disk)
            with mock.patch("room_ac_control.secure_state.write_protected", side_effect=OSError("disk full")):
                self.assertRaises(OSError, store.forget_credentials)
            self.assertTrue(store.login_on_disk)
            store.forget_credentials()
            self.assertFalse(store.login_on_disk)
            self.assertFalse(SecureState(path).login_on_disk)

    def test_failed_write_retries_even_when_values_are_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.dpapi"
            store = SecureState(path)
            original = store.write

            def denied():
                raise OSError("test access failure")

            store.write = denied
            with self.assertRaises(OSError):
                store.save_profile("account", "unit", "cool", {"tempSel": "24"})
            store.write = original
            store.save_profile("account", "unit", "cool", {"tempSel": "24"})
            self.assertEqual(SecureState(path).profile("account", "unit", "cool"), {"tempSel": "24"})


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = SecureState(persistent=False)
        self.memory = ProgramMemory(self.store)
        self.memory.use_account("sample@example.test")
        self.device, self.api = make_device()
        await self.device.update(force=True)
        self.snapshot = describe(self.device)

    def configuration(self, mode, temp, fan="3", night="0"):
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["mode"] = mode
        for key, value in {
            "machMode": {"Cool": "1", "Heat": "4"}[mode],
            "tempSel": temp,
            "windSpeed": fan,
            "silentSleepStatus": night,
        }.items():
            snapshot["controls"][key]["value"] = value
            snapshot["controls"][key]["reported"] = True
        return snapshot

    async def test_modes_nights_accounts_and_units_remain_independent(self):
        self.memory.remember_mode(self.configuration("Cool", 22))
        self.memory.remember_mode(self.configuration("Heat", 28, "1"))
        self.memory.remember_mode(self.configuration("Cool", 24, "2", "1"))
        self.assertEqual(
            self.memory.mode_values(self.snapshot, {"machMode": "1", "silentSleepStatus": "0"})["tempSel"], "22"
        )
        self.assertEqual(
            self.memory.mode_values(self.snapshot, {"machMode": "4", "silentSleepStatus": "0"})["tempSel"], "28"
        )
        night = self.memory.mode_values(self.snapshot, {"machMode": "1", "silentSleepStatus": "1"})
        self.assertEqual((night["tempSel"], night["windSpeed"]), ("24", "2"))
        other = copy.deepcopy(self.snapshot)
        other["id"] = "other-unit"
        self.assertNotIn("tempSel", self.memory.mode_values(other, {"machMode": "1"}))
        self.memory.use_account("other@example.test")
        self.assertNotIn("tempSel", self.memory.mode_values(self.snapshot, {"machMode": "1"}))

    async def test_latest_config_updates_and_unsupported_values_are_dropped(self):
        self.memory.remember_mode(self.configuration("Cool", 22))
        self.memory.remember_mode(self.configuration("Cool", 25, "1"))
        restored = self.memory.mode_values(self.snapshot, {"machMode": "1", "silentSleepStatus": "0"})
        self.assertEqual((restored["tempSel"], restored["windSpeed"]), ("25", "1"))
        changed = copy.deepcopy(self.snapshot)
        changed["controls"]["tempSel"]["max"] = 20
        self.assertNotIn("tempSel", self.memory.mode_values(changed, {"machMode": "1"}))
        self.assertNotIn("onOffStatus", restored)
        self.assertNotIn("selfCleaningStatus", restored)

    async def test_controller_saves_accepted_config_and_not_rejected_commands(self):
        controller = Controller(memory=self.memory)
        controller.devices[self.device.unique_id] = self.device
        await controller.action(self.device.unique_id, "configure", {"tempSel": "26", "windSpeed": "1"})
        restored = self.memory.mode_values(self.snapshot, {"machMode": "1", "silentSleepStatus": "0"})
        self.assertEqual((restored["tempSel"], restored["windSpeed"]), ("26", "1"))
        self.api.accepted = False
        with self.assertRaises(ApiError):
            await controller.action(self.device.unique_id, "configure", {"tempSel": "29"})
        self.assertEqual(
            self.memory.mode_values(self.snapshot, {"machMode": "1", "silentSleepStatus": "0"})["tempSel"], "26"
        )

    def switched_off(self, mode="0"):
        """The AC off, reporting another mode than the one it last ran in, as some units do."""
        snapshot = copy.deepcopy(self.snapshot)
        snapshot["power"] = "Off"
        snapshot["controls"]["machMode"]["value"] = mode
        snapshot["controls"]["silentSleepStatus"]["value"] = "0"
        return snapshot

    async def test_an_off_ac_turns_on_in_the_mode_and_settings_it_last_ran_in(self):
        self.memory.remember_mode(self.configuration("Cool", 22))
        self.memory.remember_mode(self.configuration("Heat", 28, "1", night="1"))
        off = self.switched_off()
        self.assertEqual(self.memory.last_mode(off), {"machMode": "4", "silentSleepStatus": "1"})
        restored = self.memory.mode_values(off, {})
        self.assertEqual((restored["machMode"], restored["tempSel"], restored["windSpeed"]), ("4", "28", "1"))
        # A mode chosen before turning on wins over the remembered one.
        self.assertEqual(self.memory.mode_values(off, {"machMode": "1", "silentSleepStatus": "0"})["tempSel"], "22")
        # While the AC runs, its reported mode is the one in use.
        self.assertEqual(self.memory.last_mode(self.snapshot), {})
        self.assertEqual(self.memory.mode_values(self.snapshot, {})["tempSel"], "22")

    async def test_last_mode_skips_night_outside_cool_and_heat_and_is_kept_per_account(self):
        fan = copy.deepcopy(self.configuration("Cool", 22))
        fan["controls"]["machMode"]["value"] = "6"
        self.memory.remember_mode(fan)
        self.assertEqual(self.memory.last_mode(self.switched_off()), {"machMode": "6"})
        # A setting sent while off counts as choosing that mode.
        self.memory.remember_mode(self.switched_off(), {"machMode": "3", "tempSel": "25"})
        self.assertEqual(self.memory.last_mode(self.switched_off()), {"machMode": "3"})
        self.memory.use_account("other@example.test")
        self.assertEqual(self.memory.last_mode(self.switched_off()), {})
        self.assertNotIn("machMode", self.memory.mode_values(self.switched_off(), {}))

    async def test_night_from_an_earlier_mode_is_not_kept_with_the_next_one(self):
        self.memory.remember_mode(self.configuration("Heat", 28, night="1"))
        fan = self.configuration("Cool", 22, night="1")
        fan["controls"]["machMode"]["value"] = "6"
        self.memory.remember_mode(fan)
        self.memory.remember_mode(self.configuration("Cool", 22))
        self.assertEqual(self.memory.last_mode(self.switched_off()), {"machMode": "1", "silentSleepStatus": "0"})

    async def test_settings_sent_while_off_keep_the_rest_of_the_mode_and_the_last_mode(self):
        self.memory.remember_mode(self.configuration("Heat", 28, "1"))
        off = self.switched_off()
        off["controls"]["windSpeed"]["value"] = "5"
        # Self-clean while off chooses no mode; the AC's reported Auto must not replace Heat.
        self.memory.remember_mode(off, {"selfCleaningStatus": "1"})
        self.assertEqual(self.memory.last_mode(off)["machMode"], "4")
        # A temperature applied while off keeps Heat's remembered fan, not the fan the off AC reports.
        self.memory.remember_mode(off, {"machMode": "4", "silentSleepStatus": "0", "tempSel": "26"})
        restored = self.memory.mode_values(off, {})
        self.assertEqual((restored["tempSel"], restored["windSpeed"]), ("26", "1"))

    async def test_turning_on_from_the_window_sends_the_last_mode(self):
        self.memory.remember_mode(self.configuration("Heat", 27))
        device, api = make_device(power="0")
        await device.update(force=True)
        off = describe(device)
        off["controls"]["machMode"]["value"] = "0"
        controller = Controller(memory=self.memory)
        controller.devices[device.unique_id] = device
        await controller.action(device.unique_id, "on", self.memory.mode_values(off, {}))
        sent = api.sent[-1][1]
        self.assertEqual((str(sent["onOffStatus"]), str(sent["machMode"]), str(sent["tempSel"])), ("1", "4", "27"))

    async def test_native_preset_parameters_are_saved_per_category(self):
        spec = self.snapshot["controls"]["tempSel"]
        cool = {"category": "iot_cool", "parameters": [spec]}
        heat = {"category": "iot_heat", "parameters": [spec]}
        self.memory.remember_function(self.snapshot["id"], "startProgram", "iot_cool", {"tempSel": "23"})
        self.memory.remember_function(self.snapshot["id"], "startProgram", "iot_heat", {"tempSel": "28"})
        self.assertEqual(self.memory.function_values(self.snapshot["id"], "startProgram", cool), {"tempSel": "23"})
        self.assertEqual(self.memory.function_values(self.snapshot["id"], "startProgram", heat), {"tempSel": "28"})

    async def test_persistence_failure_does_not_report_accepted_command_as_failed(self):
        def unavailable(*args):
            raise OSError("test disk error")

        self.store.save_profile = unavailable
        controller = Controller(memory=self.memory)
        controller.devices[self.device.unique_id] = self.device
        result = await controller.action(self.device.unique_id, "configure", {"tempSel": "26"})
        self.assertIn("Command accepted", result)
        self.assertIn("could not be saved", result)

    async def test_native_preset_switch_synchronizes_the_selected_mode(self):
        categories = {}
        for name, mode in (("iot_cool", "1"), ("iot_heat", "4")):
            categories[name] = HonCommand(
                "startProgram",
                {
                    "parameters": {
                        "onOffStatus": {"typology": "fixed", "fixedValue": "1"},
                        "machMode": {"typology": "fixed", "fixedValue": mode},
                        "tempSel": {
                            "typology": "range",
                            "minimumValue": "16",
                            "maximumValue": "30",
                            "incrementValue": "1",
                            "defaultValue": "22",
                        },
                    }
                },
                self.device,
                categories=categories,
                category_name="PROGRAM." + name.upper(),
            )
        self.device.commands["startProgram"] = categories["iot_cool"]
        controller = Controller(memory=self.memory)
        controller.devices[self.device.unique_id] = self.device
        await controller.action(
            self.device.unique_id,
            "execute",
            {"command": "startProgram", "category": "iot_heat", "parameters": {"tempSel": "28"}},
        )
        self.assertEqual(describe(self.device)["mode"], "Heat")
        self.assertEqual(
            self.memory.mode_values(self.snapshot, {"machMode": "4", "silentSleepStatus": "0"})["tempSel"], "28"
        )
        form = {"category": "iot_heat", "parameters": [self.snapshot["controls"]["tempSel"]]}
        self.assertEqual(self.memory.function_values(self.snapshot["id"], "startProgram", form), {"tempSel": "28"})
