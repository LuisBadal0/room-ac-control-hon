"""hOn's current sign-in and when the app uses it, against a local stand-in for hOn.

The stand-in listens on this computer and every hOn address points to it. A request to
anywhere else is stopped before it is sent and fails the test.
"""

import asyncio
import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
from pyhon import const
from pyhon.connection.api import HonAPI
from pyhon.exceptions import HonAuthenticationError
from yarl import URL

from room_ac_control import cloud_login, cloud_timers, weather
from room_ac_control.ac_model import SessionError
from room_ac_control.cloud_login import CODE_NEEDED, ENDED, LIMITED, NO_LIST, REFUSED, CloudAPI, SignInLimits
from room_ac_control.controller import ControlError, Controller
from room_ac_control.diagnostics import diagnostics, quiet_library_logs
from room_ac_control.program_memory import ProgramMemory
from room_ac_control.secure_state import SecureState
from room_ac_control.translations import PORTUGUESE

ARCHIVE = Path(__file__).resolve().parent / "fixtures" / "pyhon" / "ac_1263"
EMAIL = "fixture+ac@example.test"
PASSWORD = "fake p&ss=w+rd%20/é"


def fixture(name):
    return json.loads((ARCHIVE / f"{name}.json").read_text(encoding="utf-8"))


quiet_library_logs()  # pyhOn logs a failed sign-in in full; the app silences it too.


class FakeHon:
    """The parts of hOn the app calls, with its sign-in rules."""

    def __init__(self):
        self.calls = []
        self.authorize = None  # (status, body) to answer instead of checking the password.
        self.refresh_works = True
        self.refresh_same_id = False
        self.refresh_status = None
        self.refuse_everything = False
        self.refused_path = None
        self.list_answer = None
        self.sessions = {}
        self.valid = set()
        self.valid_cognito = None  # Set to also check the other token.
        self.issued = 0

    def count(self, path):
        return sum(called.endswith(path) for called in self.calls)

    def issue(self, id_token=None):
        self.issued += 1
        tokens = {"id_token": id_token or f"id-{self.issued}", "cognito_token": f"cognito-{self.issued}"}
        if self.valid_cognito is not None:
            self.valid_cognito.add(tokens["cognito_token"])
        if id_token is None:
            self.valid.add(tokens["id_token"])
            self.newest = tokens["id_token"]
        return web.json_response({"tokens": tokens})

    def expire(self):
        self.valid.clear()

    async def handle(self, request):
        path = request.path
        self.calls.append(path)
        if path == "/ciam/authorize":
            if self.authorize:
                status, body = self.authorize
                return web.Response(status=status, text=body)
            if request.query["username"] != EMAIL or request.query["password"] != PASSWORD:
                return web.json_response({"code": "AUTH-INV-PARAM"}, status=401)
            session_id = f"session-{len(self.sessions) + 1}"
            self.sessions[session_id] = request.query["code_challenge"]
            return web.json_response({"session_id": session_id})
        if path == "/ciam/token":
            body = await request.json()
            digest = hashlib.sha256(body["code_verifier"].encode()).digest()
            assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.sessions[body["session_id"]]
            return self.issue()
        if path == "/ciam/refresh":
            body = await request.json()
            if self.refresh_status:
                return web.json_response({}, status=self.refresh_status)
            if not self.refresh_works or body["session_id"] not in self.sessions:
                return web.json_response({"code": "AUTH-SESSION-NOT-FOUND"}, status=401)
            return self.issue(self.newest if self.refresh_same_id else None)
        if path.startswith("/services/"):  # The older sign-in page is gone.
            return web.Response(status=404, text="Not found")
        known = self.valid_cognito is None or request.headers.get("cognito-token") in self.valid_cognito
        if (
            self.refuse_everything
            or path == self.refused_path
            or not known
            or request.headers.get("id-token") not in self.valid
        ):
            return web.json_response({"message": "Forbidden"}, status=403)
        if path == "/unified-api/v1/view/appliance-list":
            appliances = {"payload": {"appliances": [fixture("appliance_data")]}}
            return web.json_response(self.list_answer or {"modules": {"applianceList": appliances}})
        if path == "/commands/v1/retrieve":
            return web.json_response({"payload": {**fixture("commands"), "resultCode": "0"}})
        if path == "/commands/v1/context":
            return web.json_response({"payload": fixture("attributes")})
        return web.json_response({})


class FakeHonCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hon = FakeHon()
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self.hon.handle)
        server = TestServer(app)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        address = str(server.make_url("")).rstrip("/")
        self.replace(const, "API_URL", address)
        self.replace(const, "AUTH_API", address)
        self.replace(cloud_timers, "BASE", address + "/cron/v1/air-conditioner")
        self.replace(weather, "URLS", (address + "/commands/v1/weather",))
        outside, send = [], aiohttp.ClientSession._request

        async def local_only(session, method, url, **kwargs):
            if URL(url).host != "127.0.0.1":
                outside.append(URL(url).host)
                raise AssertionError("A test tried to leave this computer")
            return await send(session, method, url, **kwargs)

        self.replace(aiohttp.ClientSession, "_request", local_only)
        # The app handles most errors, so check what was stopped, not only that it was.
        self.addCleanup(lambda: self.assertEqual(outside, []))
        self.now = 1000.0
        self.limits = SignInLimits(clock=lambda: self.now)

    def replace(self, target, name, value):
        patcher = patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def api(self, session_id="", on_session=None):
        session = aiohttp.ClientSession()
        self.addAsyncCleanup(session.close)
        return await CloudAPI(EMAIL, PASSWORD, session, self.limits, session_id, on_session).create()


class SessionTests(FakeHonCase):
    async def test_signing_in_once_serves_every_later_request(self):
        api = await self.api()
        for _ in range(3):
            self.assertEqual((await api.load_appliances())[0]["applianceTypeName"], "AC")
        self.assertEqual(
            (self.hon.count("/authorize"), self.hon.count("/token"), self.hon.count("/refresh")), (1, 1, 0)
        )
        self.assertEqual(api.auth.id_token, self.hon.newest)
        self.assertEqual([api.auth.session_id], list(self.hon.sessions))

    async def test_an_expired_token_is_renewed_without_the_password(self):
        api = await self.api()
        await api.load_appliances()
        for renewals in (1, 2):
            self.hon.expire()
            self.now += 8 * 3600
            await api.load_appliances()
            self.assertEqual((self.hon.count("/authorize"), self.hon.count("/refresh")), (1, renewals))

    async def test_a_saved_session_is_continued_without_the_password(self):
        first = await self.api()
        await first.load_appliances()
        second = await self.api(session_id=first.auth.session_id)
        await second.load_appliances()
        self.assertEqual((self.hon.count("/authorize"), self.hon.count("/refresh")), (1, 1))

    async def test_a_saved_session_hon_no_longer_knows_signs_in_again(self):
        api = await self.api(session_id="old-session")
        await api.load_appliances()
        self.assertEqual(self.hon.count("/authorize"), 1)
        self.assertEqual(api.auth.session_id, "session-1")

    async def test_a_session_that_cannot_be_renewed_sends_the_password_at_most_hourly(self):
        # What hOn limits is a password sign-in on every status refresh.
        for same_id in (False, True):
            with self.subTest(renewal_returns_the_same_token=same_id):
                self.hon.calls.clear()
                self.hon.refresh_works, self.hon.refresh_same_id = same_id, same_id
                self.now += 10 * 3600
                api = await self.api()
                await api.load_appliances()
                self.hon.expire()
                self.now += 600
                await api.load_appliances()  # The first automatic sign-in is allowed.
                self.assertEqual(self.hon.count("/authorize"), 2)
                self.hon.expire()
                self.now += 600
                with self.assertRaisesRegex(ControlError, "ended this session"):
                    await api.load_appliances()
                for _ in range(20):
                    self.now += 60
                    with self.assertRaises(ControlError):
                        await api.load_appliances()
                self.assertEqual(self.hon.count("/authorize"), 2)
                self.now += 3600
                await api.load_appliances()
                self.assertEqual(self.hon.count("/authorize"), 3)

    async def test_a_request_hon_always_refuses_does_not_keep_signing_in(self):
        self.hon.refuse_everything = True
        api = await self.api()
        with self.assertRaisesRegex(SessionError, REFUSED):  # Not a wrong password.
            await api.load_appliances()
        self.assertEqual((self.hon.count("/authorize"), self.hon.count("/refresh")), (1, 0))
        for _ in range(30):  # Two and a half hours.
            self.now += 301
            with self.assertRaises(ControlError):
                await api.load_appliances()
        self.assertLessEqual(self.hon.count("/authorize"), 4)

    async def test_one_address_hon_always_refuses_never_uses_the_password(self):
        api = await self.api()
        await api.load_appliances()
        self.hon.refused_path = "/commands/v1/weather"
        for _ in range(30):
            self.now += 301
            with self.assertRaisesRegex(SessionError, REFUSED):
                async with api._hon.get(const.API_URL + self.hon.refused_path):
                    pass
            await api.load_appliances()
        self.assertEqual(self.hon.count("/authorize"), 1)

    async def test_one_odd_answer_to_a_renewal_keeps_the_session(self):
        for status in (403, 404, 408):
            with self.subTest(status=status):
                self.hon.calls.clear()
                api = await self.api()
                await api.load_appliances()
                self.hon.expire()
                self.now += 8 * 3600
                self.hon.refresh_status = status
                with self.assertRaises(ConnectionError):
                    await api.load_appliances()
                self.hon.refresh_status = None
                await api.load_appliances()
                self.assertEqual(self.hon.count("/authorize"), 1)

    async def test_renewals_that_never_work_end_in_the_password(self):
        self.hon.refresh_status = 404
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.now += 8 * 3600
        with self.assertRaises(ConnectionError):
            await api.load_appliances()
        self.assertEqual(len(await api.load_appliances()), 1)
        self.assertEqual(self.hon.count("/authorize"), 2)

    async def test_a_renewal_that_replaces_only_one_token_is_used(self):
        self.hon.refresh_same_id, self.hon.valid_cognito = True, set()
        api = await self.api()
        await api.load_appliances()
        self.hon.valid_cognito.clear()
        self.now += 3600
        await api.load_appliances()
        self.assertEqual((self.hon.count("/authorize"), self.hon.count("/refresh")), (1, 1))
        self.assertEqual(api.auth.session_id, "session-1")

    async def test_a_saved_session_renewed_with_refused_tokens_uses_the_password(self):
        await (await self.api()).load_appliances()
        self.hon.refresh_same_id = True
        self.hon.expire()
        api = await self.api(session_id="session-1")
        self.assertEqual(len(await api.load_appliances()), 1)
        self.assertEqual((self.hon.count("/authorize"), self.hon.count("/refresh")), (2, 1))

    async def test_each_session_is_reported_to_be_saved(self):
        reported = []
        api = await self.api(on_session=reported.append)
        await api.load_appliances()
        self.assertEqual(reported, ["session-1"])
        self.hon.refresh_works = False
        self.hon.expire()
        self.now += 3600
        await api.load_appliances()
        self.assertEqual(reported, ["session-1", "session-2"])

    async def test_one_refused_request_leaves_the_others_working(self):
        self.hon.refresh_works = False
        api = await self.api()
        await api.load_appliances()
        self.limits.start_automatic()  # No password sign-in is allowed for an hour.
        self.now += 600
        self.hon.refuse_everything = True
        with self.assertRaises(ControlError):
            await api.load_appliances()
        self.hon.refuse_everything = False
        self.assertEqual(len(await api.load_appliances()), 1)
        self.assertEqual(self.hon.count("/authorize"), 1)

    async def test_a_request_that_gives_up_does_not_cut_a_sign_in_short(self):
        # The weather gives up after ten seconds, and may be the one that started a sign-in.
        self.hon.refresh_works = False
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.now += 8 * 3600
        sign_in = api.auth._sign_in

        async def slow():
            await asyncio.sleep(0.4)
            return await sign_in()

        with patch.object(api.auth, "_sign_in", slow), self.assertRaises(TimeoutError):
            await asyncio.wait_for(api.load_appliances(), timeout=0.2)
        self.assertEqual(len(await api.load_appliances()), 1)
        self.assertEqual(self.hon.count("/authorize"), 2)

    async def test_a_long_outage_sends_the_password_at_most_hourly(self):
        self.hon.refresh_works = False
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.hon.authorize = (503, "")
        for _ in range(36):  # Three hours.
            self.now += 300
            with self.assertRaises((ConnectionError, ControlError)):
                await api.load_appliances()
        self.assertLessEqual(self.hon.count("/authorize") - 1, 3)

    async def test_a_password_that_could_not_be_sent_is_tried_again_soon(self):
        self.hon.refresh_works = False
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.now += 600
        address = const.API_URL
        refusing = type(api.auth)._request

        async def offline(session, method, path, **kwargs):
            const.API_URL = "http://127.0.0.1:1" if path == "authorize" else address
            try:
                return await refusing(session, method, path, **kwargs)
            finally:
                const.API_URL = address

        with patch.object(type(api.auth), "_request", offline), self.assertRaises(ConnectionError):
            await api.load_appliances()
        self.now += SignInLimits.UNREACHABLE
        self.assertEqual(len(await api.load_appliances()), 1)

    async def test_a_password_hon_refuses_is_not_sent_again_on_its_own(self):
        self.hon.refresh_works = False
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.hon.authorize = (401, '{"code": "AUTH-INV-PARAM"}')  # Changed on the phone.
        for _ in range(5):
            self.now += 2 * 3600
            with self.assertRaises(HonAuthenticationError):
                await api.load_appliances()
        self.assertEqual(self.hon.count("/authorize"), 2)

    async def test_an_outage_during_renewal_keeps_the_session_and_the_password_home(self):
        api = await self.api()
        await api.load_appliances()
        self.hon.expire()
        self.now += 3600
        self.hon.refresh_status = 503
        with self.assertRaises(ConnectionError):
            await api.load_appliances()
        self.hon.refresh_status = None
        await api.load_appliances()
        self.assertEqual(self.hon.count("/authorize"), 1)


class RefusalTests(FakeHonCase):
    async def test_being_limited_stops_sign_ins_for_a_while(self):
        for answer in ((429, "{}"), (500, '{"message": "Rate exceeded"}')):
            with self.subTest(answer=answer):
                self.hon.calls.clear()
                self.hon.authorize = answer
                with self.assertRaises(ControlError) as caught:
                    await (await self.api()).load_appliances()
                self.assertEqual(str(caught.exception), LIMITED)
                with self.assertRaises(ControlError):  # Also for the next sign-in someone starts.
                    await (await self.api()).load_appliances()
                self.assertEqual(self.hon.count("/authorize"), 1)
                self.now += SignInLimits.PAUSE + 1

    async def test_refused_credentials_a_code_and_unfamiliar_answers(self):
        cases = (
            ((401, '{"code": "AUTH-INV-PARAM"}'), HonAuthenticationError),
            ((200, '{"session_id": "s", "mfa_required": true}'), ControlError),
            ((401, '{"code": "AUTH-2FA-REQUIRED"}'), ControlError),
            ((503, "<html>"), ConnectionError),
            ((200, "<html>"), ValueError),
            ((302, ""), ValueError),
        )
        for answer, expected in cases:
            with self.subTest(answer=answer):
                self.hon.calls.clear()
                self.hon.authorize = answer
                with self.assertRaises(expected):
                    await (await self.api()).load_appliances()
                self.assertEqual(self.hon.calls, ["/ciam/authorize"])

    async def test_a_lost_connection_does_not_carry_the_password(self):
        api = await self.api()
        with (
            patch.object(const, "API_URL", "http://127.0.0.1:1"),
            self.assertRaises(ConnectionError) as caught,
        ):
            await api.load_appliances()
        self.assertNotIn("password", str(caught.exception))

    async def test_a_list_hon_could_not_load_is_not_an_empty_account(self):
        self.hon.list_answer = {"success": True, "modules": {"applianceList": {"success": False}}}
        with self.assertRaises(ControlError) as caught:
            await (await self.api()).load_appliances()
        self.assertEqual(str(caught.exception), NO_LIST)
        self.assertEqual(self.hon.count("/authorize"), 1)

    def test_messages_are_translated(self):
        for message in (LIMITED, CODE_NEEDED, ENDED, NO_LIST, REFUSED):
            self.assertIn(message, PORTUGUESE)


class ConnectTests(FakeHonCase):
    """What signing in does, through the controller the app uses."""

    def controller(self):
        controller = Controller()
        self.addAsyncCleanup(controller.close)
        return controller

    async def test_the_current_sign_in_takes_over_when_the_older_one_fails(self):
        controller = self.controller()
        snapshots = await controller.connect(EMAIL, PASSWORD)
        self.assertEqual([snapshot["mode"] for snapshot in snapshots], ["Dry"])
        self.assertEqual(controller.session_id, "session-1")
        self.assertEqual(self.hon.count("/authorize"), 1)
        self.assertIn("older_sign_in_failed", [event["event"] for event in diagnostics.report()["events"]])

    async def test_the_current_sign_in_takes_over_when_the_older_one_lists_nothing(self):
        async def nothing(api):
            return []

        with patch.object(HonAPI, "load_appliances", nothing):
            controller = self.controller()
            await controller.connect(EMAIL, PASSWORD)
        self.assertEqual(controller.session_id, "session-1")

    async def test_a_working_older_sign_in_is_left_alone(self):
        async def older(api):
            return [{"applianceTypeName": "WM"}]

        with patch.object(HonAPI, "load_appliances", older), self.assertRaisesRegex(ControlError, "No AC found"):
            await self.controller().connect(EMAIL, PASSWORD)
        self.assertEqual(self.hon.calls, [])

    async def test_choosing_the_new_sign_in_skips_the_older_one(self):
        controller = self.controller()
        await controller.connect(EMAIL, PASSWORD, current_first=True)
        self.assertEqual(controller.session_id, "session-1")
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (0, 1))
        self.hon.calls.clear()
        # The next start continues the session without the password.
        await self.controller().connect(EMAIL, PASSWORD, "session-1", current_first=True)
        self.assertEqual(self.hon.calls[0], "/ciam/refresh")
        self.assertEqual(self.hon.count("/authorize") + self.hon.count("/expid_Login"), 0)

    async def test_choosing_the_older_sign_in_uses_it_even_with_a_saved_session(self):
        async def older(api):
            return [{"applianceTypeName": "WM"}]

        with patch.object(HonAPI, "load_appliances", older), self.assertRaisesRegex(ControlError, "No AC found"):
            await self.controller().connect(EMAIL, PASSWORD, "session-1")
        self.assertEqual(self.hon.calls, [])

    async def test_when_the_chosen_older_sign_in_fails_the_saved_session_continues(self):
        await self.controller().connect(EMAIL, PASSWORD)
        self.hon.calls.clear()
        controller = self.controller()
        await controller.connect(EMAIL, PASSWORD, "session-1")
        self.assertEqual(controller.session_id, "session-1")
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (1, 0))

    async def test_a_password_the_new_sign_in_refuses_is_not_tried_on_the_older_one(self):
        with self.assertRaises(HonAuthenticationError):
            await self.controller().connect(EMAIL, "wrong", current_first=True)
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (0, 1))

    async def test_trying_again_after_a_failed_list_continues_the_session(self):
        self.hon.list_answer = {"modules": {"applianceList": {"success": False}}}
        controller = self.controller()
        for _ in range(3):
            with self.assertRaises(ControlError):
                await controller.connect(EMAIL, PASSWORD, current_first=True)
        self.hon.list_answer = None
        await controller.connect(EMAIL, PASSWORD, current_first=True)
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (0, 1))
        with self.assertRaises(HonAuthenticationError):  # Another password is not let in by it.
            await controller.connect(EMAIL, "wrong")

    async def test_trying_the_older_sign_in_again_gives_the_new_one_the_password_once(self):
        self.hon.list_answer = {"modules": {"applianceList": {"success": False}}}
        controller = self.controller()
        for _ in range(3):
            with self.assertRaises(ControlError):
                await controller.connect(EMAIL, PASSWORD)
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (3, 1))

    async def test_the_older_sign_in_still_helps_when_the_current_one_is_down(self):
        async def older(api):
            return [fixture("appliance_data")] if type(api) is HonAPI else await current(api)

        current = CloudAPI.load_appliances
        self.hon.refresh_status = 503
        controller = self.controller()
        with patch.object(HonAPI, "load_appliances", older):
            _, appliances = await self.signed_in(controller, "session-1")
        self.assertIn("new_sign_in_failed", [event["event"] for event in diagnostics.report()["events"]])
        self.assertEqual(len(appliances), 1)
        self.assertEqual(self.hon.count("/authorize"), 0)

    async def signed_in(self, controller, session_id):
        controller.session = aiohttp.ClientSession()
        return await controller.sign_in(EMAIL, PASSWORD, session_id, current_first=True)

    async def test_a_pause_survives_a_restart(self):
        state = SecureState(persistent=False)
        self.hon.authorize = (429, "{}")
        for _ in range(2):
            controller = self.controller()  # A new one, as after a restart.
            controller.memory = ProgramMemory(state)
            with self.assertRaises(ControlError) as caught:
                await controller.connect(EMAIL, PASSWORD)
            self.assertEqual(str(caught.exception), LIMITED)
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (1, 1))
        state.data["sign_in_pause"] = 1.0  # Over.
        self.assertEqual(state.sign_in_pause(), 0)

    async def test_a_session_started_later_is_kept_for_the_next_start(self):
        state = SecureState(persistent=False)
        controller = self.controller()
        controller.memory = ProgramMemory(state)
        await controller.connect(EMAIL, PASSWORD)
        state.save_credentials(EMAIL, PASSWORD, controller.session_id)
        self.hon.refresh_works = False
        self.hon.expire()
        controller.api.auth._obtained = float("-inf")  # Hours later.
        await controller.api.load_appliances()
        self.assertEqual(state.session_id(), "session-2")

    async def test_a_wrong_password_is_tried_once(self):
        controller = self.controller()
        with self.assertRaises(HonAuthenticationError):
            await controller.connect(EMAIL, "wrong")
        self.assertEqual(self.hon.count("/authorize"), 1)
        self.assertEqual(controller.session_id, "")

    async def test_signing_in_again_does_not_reset_a_pause(self):
        controller = self.controller()
        self.hon.authorize = (429, "{}")
        for _ in range(3):
            with self.assertRaises(ControlError) as caught:
                await controller.connect(EMAIL, PASSWORD)
            self.assertEqual(str(caught.exception), LIMITED)
        # Neither sign-in gets the password while hOn asks for a pause.
        self.assertEqual((self.hon.count("/expid_Login"), self.hon.count("/authorize")), (1, 1))


class SavedSessionTests(unittest.TestCase):
    def test_the_session_is_saved_encrypted_with_the_account_and_removed_with_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.dpapi"
            state = SecureState(path)
            self.assertEqual(state.session_id(), "")
            state.save_credentials(EMAIL, PASSWORD, "session-fixture")
            self.assertNotIn(b"session-fixture", path.read_bytes())
            self.assertEqual(SecureState(path).session_id(), "session-fixture")
            state.save_session(EMAIL, "session-later")  # Started while the app ran.
            self.assertEqual(SecureState(path).session_id(), "session-later")
            state.save_session("other@example.test", "session-other")
            self.assertEqual(state.session_id(), "session-later")
            state.save_credentials(EMAIL, PASSWORD)  # The older sign-in worked again.
            self.assertEqual(SecureState(path).session_id(), "")
            state.save_credentials(EMAIL, PASSWORD, "session-fixture")
            state.forget_credentials()
            state.save_session(EMAIL, "session-late")  # Signed out: nothing is saved again.
            self.assertEqual(SecureState(path).session_id(), "")


class PreferenceTests(unittest.TestCase):
    def test_the_choice_is_kept_after_a_restart_and_after_signing_out(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.dpapi"
            state = SecureState(path)
            self.assertFalse(state.current_sign_in())  # The older one unless chosen.
            state.save_current_sign_in(True)
            state.save_credentials(EMAIL, PASSWORD, "session-fixture")
            state.forget_credentials()
            self.assertTrue(SecureState(path).current_sign_in())
            state.save_current_sign_in(False)
            self.assertFalse(SecureState(path).current_sign_in())

    def test_odd_values_are_not_a_choice(self):
        state = SecureState(persistent=False)
        with self.assertRaises(ValueError):
            state.save_current_sign_in("yes")
        state.data["current_sign_in"] = "yes"
        self.assertFalse(state.current_sign_in())


class InterfaceTests(unittest.TestCase):
    def test_tokens_never_print_their_values(self):
        self.assertNotIn("secret", repr(cloud_login.Tokens("secret-id", "secret-cognito")))


if __name__ == "__main__":
    unittest.main()
