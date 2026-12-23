"""Client for the MyLife OS API. The bot keeps no data and no business rules of its own."""

from typing import Any
from zoneinfo import ZoneInfo

import httpx


class ApiError(Exception):
    """The API refused the request. ``message`` is written for the user."""

    def __init__(self, message: str, code: str = "error", status: int = 0):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


class NotLinked(ApiError):
    pass


def _raise_for(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        error = response.json()["error"]
        message, code = error["message"], error["code"]
    except (ValueError, KeyError, TypeError):
        message, code = "The server had a problem. Please try again.", "server_error"
    raise (NotLinked if code == "telegram_not_linked" else ApiError)(message, code, response.status_code)


class Api:
    """Requests made on behalf of one Telegram user."""

    def __init__(self, http: httpx.AsyncClient, telegram_id: int):
        self._http = http
        self._headers = {"X-Telegram-User-Id": str(telegram_id)}
        self._me: dict | None = None

    async def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = await self._http.request(method, f"/api/v1/{path}", headers=self._headers, **kwargs)
        except httpx.HTTPError as exc:
            raise ApiError("The server cannot be reached right now. Please try again soon.", "unreachable") from exc
        _raise_for(response)
        return response

    async def get(self, path: str, **params) -> Any:
        return (await self._send("GET", path, params=params)).json()

    async def post(self, path: str, **data) -> Any:
        response = await self._send("POST", path, json=data)
        return response.json() if response.content else None

    async def patch(self, path: str, **data) -> Any:
        return (await self._send("PATCH", path, json=data)).json()

    async def delete(self, path: str, **params) -> None:
        await self._send("DELETE", path, params=params)

    async def download(self, path: str) -> bytes:
        return (await self._send("GET", path)).content

    async def me(self) -> dict:
        if self._me is None:
            self._me = await self.get("accounts/me/")
        return self._me

    async def zone(self) -> ZoneInfo:
        return ZoneInfo((await self.me())["timezone"])


class ServiceApi:
    """Requests the bot makes for itself."""

    def __init__(self, http: httpx.AsyncClient):
        self._http = http

    async def _post(self, path: str, data: dict) -> httpx.Response:
        try:
            response = await self._http.post(f"/api/v1/{path}", json=data)
        except httpx.HTTPError as exc:
            raise ApiError("The server cannot be reached right now. Please try again soon.", "unreachable") from exc
        _raise_for(response)
        return response

    async def link(self, code: str, telegram_id: int, username: str, first_name: str) -> dict:
        data = {"code": code, "telegram_id": telegram_id, "username": username, "first_name": first_name}
        return (await self._post("accounts/telegram/link/", data)).json()

    async def heartbeat(self, instance_id: str, started_at: str, version: str) -> None:
        data = {"service": "telegram-bot", "instance_id": instance_id, "started_at": started_at, "version": version}
        await self._post("system/heartbeat/", data)


def create_http(api_url: str, service_token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=api_url, headers={"X-Bot-Token": service_token}, timeout=30)
