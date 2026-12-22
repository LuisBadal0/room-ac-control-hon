"""How the app signs in to hOn: as the current hOn app does, not with pyhOn's older sign-in.

The protocol was checked against hOn 2.32.11: /ciam/authorize takes the password once,
/ciam/token returns the tokens and /ciam/refresh renews them with the session id.

Repeated password sign-ins are what hOn is known to react to: it limits them, and then
answers as if the password were wrong. So this signs in with the password once, renews
the session from then on, and paces any later sign-in it has to make on its own.
"""

import asyncio
import base64
import hashlib
import json
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass

import aiohttp
from pyhon import const
from pyhon.connection.api import HonAPI
from pyhon.connection.handler.hon import HonConnectionHandler
from pyhon.exceptions import HonAuthenticationError
from yarl import URL

from .ac_model import ControlError, SessionError

LIMITED = "hOn is limiting sign-ins right now. Wait 15 minutes before trying again."
CODE_NEEDED = "hOn asks for a one-time code to sign in to this account, which Room AC Control cannot enter."
ENDED = "hOn ended this session. The app tries again within an hour, or sign out and sign in again."
REFUSED = "hOn did not accept this request. Wait for the next status update, then try again."
NO_LIST = "hOn could not list your ACs right now. Try again in a few minutes."


class SignInLimits:
    """How often the app may send the password. Kept across sign-ins."""

    PAUSE = 15 * 60  # After hOn says there were too many requests.
    AUTOMATIC_EVERY = 60 * 60  # Between password sign-ins nobody asked for.
    UNREACHABLE = 5 * 60  # The same, when the last one could not be sent.

    def __init__(self, clock=time.monotonic, paused=0, on_pause=None):
        self.clock = clock
        self.on_pause = on_pause  # Told how long a pause lasts, so a restart can keep it.
        self.paused_until = clock() + min(paused, self.PAUSE)
        self.next_automatic = float("-inf")

    def check(self):
        if self.clock() < self.paused_until:
            raise SessionError(LIMITED)

    def pause(self):
        self.paused_until = self.clock() + self.PAUSE
        if self.on_pause:
            self.on_pause(self.PAUSE)

    def start_automatic(self):
        if self.clock() < self.next_automatic:
            raise SessionError(ENDED)
        self.next_automatic = self.clock() + self.AUTOMATIC_EVERY

    def unreachable(self):
        self.next_automatic = min(self.next_automatic, self.clock() + self.UNREACHABLE)


@dataclass(frozen=True, eq=False, repr=False)
class Tokens:
    id_token: str
    cognito_token: str


def read_tokens(answer):
    values = answer.get("tokens")
    values = values if isinstance(values, dict) else {}
    id_token, cognito_token = values.get("id_token"), values.get("cognito_token")
    if not isinstance(id_token, str) or not isinstance(cognito_token, str) or not id_token or not cognito_token:
        return None
    return Tokens(id_token, cognito_token)


def error_code(answer):
    error = answer.get("error")
    code = answer.get("code") or (error.get("code") if isinstance(error, dict) else error)
    return str(code or "")


class CloudSession:
    """One account's session: its tokens, renewed only once hOn rejects them."""

    FRESH = 5 * 60  # Seconds in which newly issued tokens cannot have expired.

    def __init__(self, session, email, password, limits, session_id="", on_session=None):
        self._session = session
        self._email = email
        self._password = password
        self._limits = limits
        self._on_session = on_session  # Told the id of each session the password started.
        self._lock = asyncio.Lock()
        self._tasks = set()
        self._tokens = None
        self._obtained = float("-inf")
        self._unproven = False  # Renewed tokens hOn has not accepted yet.
        self._unclear = False  # Whether the last renewal got an answer that settles nothing.
        self._refusal = None  # Why hOn refused the password, once it has.
        self._paths = set()  # Addresses hOn has answered, which show whether it accepts the tokens.
        self.session_id = session_id

    @property
    def id_token(self):
        return self._tokens.id_token if self._tokens else ""

    async def tokens(self, path, rejected=None):
        """Tokens for a request to `path`; `rejected` are the ones hOn just refused for it."""
        # A request that gives up, as the weather does after ten seconds, must not cut a
        # sign-in short: hOn would have counted it and the app would have to repeat it.
        task = asyncio.ensure_future(self._tokens_after(path, rejected))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return await asyncio.shield(task)

    def accepted(self, path, tokens):
        self._paths.add(path)
        if tokens is self._tokens:
            self._unproven = False

    async def _tokens_after(self, path, rejected):
        async with self._lock:
            current = self._tokens
            if current is not None and current is not rejected:
                return current
            fresh = current is not None and self._limits.clock() - self._obtained < self.FRESH
            if fresh and not self._unproven:
                # hOn refuses this request, not the tokens: signing in again would not help.
                raise SessionError(REFUSED)
            if not fresh and self.session_id:
                if renewed := await self._renew(retry=current is not None):
                    return self._keep(renewed, unproven=True)
            if self._paths and path not in self._paths:
                # hOn may refuse this address whatever the tokens. The next request to one
                # that has worked shows whether the session itself is over.
                raise SessionError(REFUSED)
            # The old tokens stay until new ones arrive: hOn may refuse one kind of request
            # and still accept the others.
            if self._refusal:
                kind, message = self._refusal
                raise kind(message)
            if current is not None:
                self._limits.start_automatic()
            tokens = self._keep(await self._sign_in(), unproven=False)
            if self._on_session:
                self._on_session(self.session_id)
            return tokens

    def _keep(self, tokens, unproven):
        self._tokens, self._unproven, self._obtained = tokens, unproven, self._limits.clock()
        return tokens

    async def _request(self, method, path, **kwargs):
        """Status and JSON object of one sign-in request, stopping for what no retry solves."""
        self._limits.check()
        try:
            async with self._session.request(
                method,
                f"{const.API_URL}/ciam/{path}",
                headers={"user-agent": const.USER_AGENT},
                allow_redirects=False,
                **kwargs,
            ) as response:
                status, text = response.status, await response.text()
        except aiohttp.ClientConnectorError as error:
            if path == "authorize":  # The password was not sent, so it may be tried again sooner.
                self._limits.unreachable()
            raise ConnectionError(type(error).__name__) from None
        except aiohttp.ClientError as error:
            # These errors can carry the address, which holds the password.
            raise ConnectionError(type(error).__name__) from None
        if status == 429 or (status >= 400 and "rate exceeded" in text.lower()):
            self._limits.pause()
            raise SessionError(LIMITED)
        if status >= 500:
            raise ConnectionError(f"hOn answered {status}")
        try:
            answer = json.loads(text)
        except ValueError:
            answer = {}
        return status, answer if isinstance(answer, dict) else {}

    async def _renew(self, retry):
        """New tokens for this session, or None if only the password can bring them."""
        status, answer = await self._request("POST", "refresh", json={"session_id": self.session_id})
        tokens = read_tokens(answer) if status == 200 else None
        if tokens is None and (status == 401 or error_code(answer).startswith("AUTH-")):
            self.session_id = ""  # hOn no longer knows it.
        elif tokens is None and retry and not self._unclear:
            self._unclear = True  # Possibly a passing fault: ask once more before the password.
            raise ConnectionError(f"hOn answered {status} to a renewal")
        self._unclear = False
        return tokens

    async def _sign_in(self):
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        status, answer = await self._request(
            "GET",
            "authorize",
            params={"username": self._email, "password": self._password, "code_challenge": challenge},
        )
        code = error_code(answer)
        if answer.get("mfa_required") or code == "AUTH-2FA-REQUIRED":
            self._refusal = SessionError, CODE_NEEDED  # Each attempt would send another code.
        elif code or status in (400, 401, 403):
            self._refusal = HonAuthenticationError, "hOn refused the sign-in"
        if self._refusal:
            kind, message = self._refusal
            raise kind(message)
        session_id = answer.get("session_id")
        if status != 200 or not isinstance(session_id, str) or not session_id:
            raise ValueError("Unfamiliar sign-in answer")
        status, answer = await self._request(
            "POST", "token", json={"session_id": session_id, "code_verifier": verifier}
        )
        tokens = read_tokens(answer)
        if status != 200 or tokens is None:
            raise ValueError("Unfamiliar token answer")
        self.session_id = session_id
        return tokens


class CloudConnection(HonConnectionHandler):
    """pyhOn's connection with this sign-in. A refused request is sent once more."""

    def __init__(self, email, password, session, limits, session_id="", on_session=None):
        super().__init__(email, password, session=session)
        self._cloud = CloudSession(session, email, password, limits, session_id, on_session)

    @property
    def auth(self):
        return self._cloud

    async def create(self):
        return self  # pyhOn would replace the sign-in with its own here.

    @asynccontextmanager
    async def _intercept(self, method, url, *args, **kwargs):
        headers = self._HEADERS | kwargs.pop("headers", {})
        path = URL(url).path
        tokens = None
        for _ in range(3):  # As sent, with renewed tokens, then after a password sign-in.
            tokens = await self._cloud.tokens(path, rejected=tokens)
            signed = headers | {"id-token": tokens.id_token, "cognito-token": tokens.cognito_token}
            async with method(url, *args, headers=signed, **kwargs) as response:
                if response.status not in (401, 403):
                    self._cloud.accepted(path, tokens)
                    await response.json()  # Anything else is an error the caller does not expect.
                    yield response
                    return
        raise SessionError(REFUSED)


class CloudAPI(HonAPI):
    """pyhOn's API over this sign-in and hOn's current appliance list."""

    def __init__(self, email, password, session, limits, session_id="", on_session=None):
        super().__init__(email, password, session=session)
        self._connection = CloudConnection(email, password, session, limits, session_id, on_session)

    async def create(self):
        await super().create()
        self._hon_handler = self._connection
        return self

    async def load_appliances(self):
        async with self._hon.post(
            f"{const.API_URL}/unified-api/v1/view/appliance-list",
            json={"deviceId": self._hon.device.mobile_id},
        ) as response:
            answer = await response.json()
        try:
            appliances = answer["modules"]["applianceList"]["payload"]["appliances"]
        except (KeyError, TypeError):
            appliances = None
        if not isinstance(appliances, list):
            # hOn has answered this way during an outage; signing in again would not help.
            raise ControlError(NO_LIST)
        return appliances
