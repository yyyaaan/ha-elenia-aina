"""Elenia Aina API client (reverse-engineered; see AGENTS.md)."""

from __future__ import annotations

import asyncio
import base64
import json
import math
import socket
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import aiohttp
from yarl import URL

if TYPE_CHECKING:
    from collections.abc import Mapping

API_BASE = "https://api.aina.elenia.fi"
GEN_BASE = "https://public.sgp-prod.aws.elenia.fi/api/gen"

# The service token lives 2 h; renew a little early so a poll never races its expiry.
SERVICE_TOKEN_MARGIN = timedelta(minutes=5)
REQUEST_TIMEOUT = 30


class AinaApiClientError(Exception):
    """Exception to indicate a general API error."""


class AinaApiClientCommunicationError(AinaApiClientError):
    """Exception to indicate a communication error."""


class AinaApiClientAuthenticationError(AinaApiClientError):
    """Exception to indicate an authentication error."""


class AinaApiClientRateLimitError(AinaApiClientCommunicationError):
    """Exception to indicate the API is rate limiting us."""

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        """Store the backoff period requested by the API."""
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True)
class MeteringPoint:
    """A customer's metering point."""

    customer_id: str
    gsrn: str


@dataclass(frozen=True)
class MeterReading:
    """A 5-min register reading."""

    time: datetime  # UTC
    import_wh: int


@dataclass(frozen=True)
class PriceSlot:
    """A 15-min spot price, c/kWh including VAT."""

    start: datetime  # UTC
    end: datetime  # UTC
    c_per_kwh: float


@dataclass(frozen=True)
class _Response:
    status: int
    data: Any
    retry_after: int


def _parse_retry_after(headers: Mapping[str, str]) -> int:
    """Return the backoff period (whole seconds) from the Retry-After header."""
    value: float | None = None
    retry_after = headers.get("Retry-After")
    if retry_after is not None:
        with suppress(ValueError):
            value = float(retry_after)
    if value is not None and math.isfinite(value) and value >= 0:
        return math.ceil(value)
    return 60


def _error_text(data: Any) -> str:
    if isinstance(data, dict) and "error" in data:
        return str(data["error"])
    return "no details"


def _utc(naive_or_aware: str) -> datetime:
    """Parse an Elenia timestamp; naive ones are UTC."""
    parsed = datetime.fromisoformat(naive_or_aware)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _service_token_valid_until(token: str) -> datetime:
    """Read valid_until_utc from the service token's (unverified) JWT payload."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return _utc(claims["valid_until_utc"])
    except (IndexError, KeyError, TypeError, ValueError) as exception:
        msg = "Unexpected service token format"
        raise AinaApiClientError(msg) from exception


class AinaApiClient:
    """
    Client for Elenia Aina.

    Auth chain: password login (Aina cookies, 10-min access token) → application token
    → 2 h service token for the data API. The Aina session is renewed with
    /api/auth/refresh, falling back to a password login.
    """

    def __init__(
        self,
        email: str,
        password: str,
        session: aiohttp.ClientSession,
        *,
        api_base: str = API_BASE,
        gen_base: str = GEN_BASE,
    ) -> None:
        """Use a session with its own cookie jar; Aina's auth lives in cookies."""
        self._email = email
        self._password = password
        self._session = session
        self._api_base = api_base
        self._gen_base = gen_base
        self._lock = asyncio.Lock()
        self._user_id: str | None = None
        self._service_token: str | None = None
        self._service_token_valid_until = datetime.min.replace(tzinfo=UTC)
        self._metering_points: list[MeteringPoint] = []

    @property
    def user_id(self) -> str | None:
        """Return the Aina user id, known after the first authentication."""
        return self._user_id

    async def async_authenticate(self) -> str:
        """Log in and get a service token; return the Aina user id."""
        async with self._lock:
            await self._async_login()
            await self._async_renew_service_token()
        assert self._user_id is not None  # noqa: S101 set by login
        return self._user_id

    async def async_get_metering_points(self) -> list[MeteringPoint]:
        """Return the account's metering points."""
        await self._async_ensure_service_token()
        return list(self._metering_points)

    async def async_get_meter_readings(
        self, point: MeteringPoint, day: date
    ) -> list[MeterReading]:
        """Return the 5-min readings for a Finnish calendar day, oldest first."""
        data = await self._async_gen_get(
            "meter_reading",
            {"customer_ids": point.customer_id, "gsrn": point.gsrn, "day": day.isoformat()},
        )
        readings = [
            MeterReading(time=_utc(row["dt"]), import_wh=int(row["a"]))
            for row in data or []
            if row.get("a") is not None
        ]
        return sorted(readings, key=lambda reading: reading.time)

    async def async_get_spot_prices(self, day: date) -> list[PriceSlot]:
        """Return the 15-min spot prices for a Finnish calendar day."""
        data = await self._async_gen_get("market_prices_15min", {"day": day.isoformat()})
        return [
            PriceSlot(
                start=_utc(slot["startTime"]),
                end=_utc(slot["endTime"]),
                c_per_kwh=float(slot["value"]),
            )
            for slot in data or []
        ]

    # Data API

    async def _async_ensure_service_token(self) -> str:
        async with self._lock:
            if (
                self._service_token is None
                or datetime.now(UTC) >= self._service_token_valid_until - SERVICE_TOKEN_MARGIN
            ):
                await self._async_renew_service_token()
            assert self._service_token is not None  # noqa: S101 set by renewal
            return self._service_token

    async def _async_gen_get(self, endpoint: str, params: dict[str, str]) -> Any:
        """GET a data endpoint; None when Elenia has no data for the request."""
        for attempt in range(2):
            token = await self._async_ensure_service_token()
            response = await self._async_request(
                "get",
                f"{self._gen_base}/{endpoint}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
            if response.status == HTTPStatus.NOT_FOUND:
                return None
            if response.status == HTTPStatus.UNAUTHORIZED:
                if _error_text(response.data) == "unauthorized customer":
                    # Asked for data outside the customer's contract.
                    return None
                if attempt == 0:
                    async with self._lock:
                        self._service_token = None
                    continue
            self._raise_for_status(response, endpoint)
            return response.data
        msg = f"{endpoint}: service token rejected twice"
        raise AinaApiClientError(msg)

    # Auth chain

    async def _async_login(self) -> None:
        response = await self._async_request(
            "post",
            f"{self._api_base}/api/auth/login/credentials-authentication",
            json={"email": self._email, "password": self._password},
        )
        if response.status in (
            HTTPStatus.BAD_REQUEST,
            HTTPStatus.UNAUTHORIZED,
            HTTPStatus.FORBIDDEN,
        ):
            msg = f"Login rejected: {_error_text(response.data)}"
            raise AinaApiClientAuthenticationError(msg)
        self._raise_for_status(response, "login")
        if self._user_id is None:
            await self._async_discover_user_id()

    async def _async_discover_user_id(self) -> None:
        response = await self._async_request(
            "get",
            f"{self._api_base}/api/customerships",
            headers=await self._async_csrf_headers(),
        )
        self._raise_for_status(response, "customerships")
        try:
            self._user_id = str(response.data["data"]["user"]["userId"])
        except (KeyError, TypeError) as exception:
            msg = "customerships: no userId in response"
            raise AinaApiClientError(msg) from exception

    async def _async_refresh_session(self) -> bool:
        """Renew the Aina access token from the refresh cookie."""
        # Needs a JSON body: an empty one gets HTTP 500.
        response = await self._async_request(
            "post",
            f"{self._api_base}/api/auth/refresh",
            json={},
            headers=await self._async_csrf_headers(),
        )
        return response.status == HTTPStatus.OK

    async def _async_application_token(self) -> str | None:
        """Exchange the Aina session for an application token; None if the session is not valid."""
        response = await self._async_request(
            "post",
            f"{self._api_base}/api/auth/access/token/{self._user_id}/v2",
            json={},
            headers=await self._async_csrf_headers(),
        )
        if response.status != HTTPStatus.OK:
            return None
        token = self._cookie("applications_token")
        if not token:
            msg = "access token exchange returned no applications_token cookie"
            raise AinaApiClientError(msg)
        return token

    async def _async_renew_service_token(self) -> None:
        app_token = await self._async_application_token() if self._user_id else None
        if app_token is None and self._user_id and await self._async_refresh_session():
            app_token = await self._async_application_token()
        if app_token is None:
            await self._async_login()
            app_token = await self._async_application_token()
            if app_token is None:
                msg = "Aina rejected the token exchange right after login"
                raise AinaApiClientError(msg)

        response = await self._async_request(
            "get",
            f"{self._gen_base}/customer_data_and_token",
            headers={"Authorization": f"Bearer {app_token}"},
        )
        self._raise_for_status(response, "customer_data_and_token")
        try:
            token = str(response.data["token"])
            customers = response.data["customer_datas"]
            points = [
                MeteringPoint(customer_id=str(customer_id), gsrn=str(gsrn))
                for customer_id, customer in customers.items()
                for gsrn in customer.get("gsrns") or []
            ]
        except (KeyError, TypeError, AttributeError) as exception:
            msg = "customer_data_and_token: unexpected response"
            raise AinaApiClientError(msg) from exception
        self._service_token_valid_until = _service_token_valid_until(token)
        self._service_token = token
        self._metering_points = points

    async def _async_csrf_headers(self) -> dict[str, str]:
        token = self._cookie("csrf_token")
        if not token:
            await self._async_request("get", f"{self._api_base}/api/csrf-token")
            token = self._cookie("csrf_token")
        if not token:
            msg = "Aina did not provide a CSRF token"
            raise AinaApiClientError(msg)
        return {"x-csrf-token": token}

    def _cookie(self, name: str) -> str | None:
        morsel = self._session.cookie_jar.filter_cookies(URL(self._api_base)).get(name)
        return morsel.value if morsel and morsel.value else None

    # Transport

    async def _async_request(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> _Response:
        """Send a request; raise only for transport errors and rate limiting."""
        try:
            async with (
                asyncio.timeout(REQUEST_TIMEOUT),
                self._session.request(
                    method, url, json=json, params=params, headers=headers
                ) as response,
            ):
                text = await response.text()
                result = _Response(
                    status=response.status,
                    data=_parse_json(text),
                    retry_after=_parse_retry_after(response.headers),
                )
        except TimeoutError as exception:
            msg = f"Timeout talking to Elenia: {URL(url).path}"
            raise AinaApiClientCommunicationError(msg) from exception
        except (aiohttp.ClientError, socket.gaierror) as exception:
            msg = f"Error talking to Elenia: {exception}"
            raise AinaApiClientCommunicationError(msg) from exception
        if result.status == HTTPStatus.TOO_MANY_REQUESTS:
            msg = "Rate limited by Elenia"
            raise AinaApiClientRateLimitError(msg, retry_after=result.retry_after)
        return result

    @staticmethod
    def _raise_for_status(response: _Response, what: str) -> None:
        if response.status == HTTPStatus.OK:
            return
        msg = f"{what}: HTTP {response.status} ({_error_text(response.data)})"
        if response.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            raise AinaApiClientCommunicationError(msg)
        raise AinaApiClientError(msg)


def _parse_json(text: str) -> Any:
    """Parse a body; an empty one means no data (Elenia sends that for empty days)."""
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None
