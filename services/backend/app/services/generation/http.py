"""HTTP for AI providers: bounded responses, errors a user can act on, and keys that never leave their provider."""
import asyncio
import ipaddress
import json
import re
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import urljoin

import httpx

MAX_JSON_BYTES = 120 * 1024**2  # Pictures and short clips arrive as base64 inside JSON.
POLL_FAILURES = 5
BACKOFF_SECONDS = 2.0


class GenerationError(Exception):
    """A provider problem, in words that are safe to show and store."""

    def __init__(self, code: str, message: str, *, not_started: bool = False, retry_after: int | None = None):
        super().__init__(message)
        self.code, self.message = code, message[:500]
        # Whether the provider certainly did no work, so that asking again cannot cost twice.
        self.not_started, self.retry_after = not_started, retry_after


# Replaced by tests with a mock transport. Production always uses real connections.
transport: httpx.AsyncBaseTransport | None = None


def client() -> httpx.AsyncClient:
    # Proxies and .netrc credentials from the environment are not used for provider calls.
    return httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(60, connect=15), follow_redirects=False, trust_env=False)


def redact(text: str, key: str) -> str:
    """Remove the key, and anything shaped like one, from text that a provider sent back."""
    if key:
        text = text.replace(key, "[key]")
    text = re.sub(r"\b(?:sk|key|xi|AIza|AQ\.)[-_A-Za-z0-9*.]{8,}", "[key]", text)
    return " ".join(text.split())[:300]


_CREDIT_CODES = {
    "insufficient_quota", "credit_balance_exhausted", "organization_spend_limit_exceeded", "project_spend_limit_exceeded", "api_key_spend_limit_exceeded",
    "organization_usage_limit_exceeded", "payment_required", "insufficient_credits", "quota_exceeded",
}
_REFUSED_CODES = {
    "moderation_blocked", "content_policy_violation", "safety", "recitation", "prohibited_content", "spii", "blocklist", "image_safety", "image_prohibited_content",
    "image_recitation", "image_other", "content_blocked",
}


def _error_fields(body: bytes) -> tuple[str, str]:
    """The error code and message from any of the providers' documented formats."""
    try:
        data = json.loads(body)
    except ValueError:
        return "", ""
    detail = data.get("error", data.get("detail", "")) if isinstance(data, dict) else ""
    if isinstance(detail, list):  # A list of validation problems.
        detail = detail[0] if detail else ""
    if isinstance(detail, dict):
        code = detail.get("code") if isinstance(detail.get("code"), str) else None
        return str(code or detail.get("type") or detail.get("status") or ""), str(detail.get("message") or detail.get("msg") or "")
    return "", str(detail)


def error_for(name: str, status: int, body: bytes, headers: httpx.Headers, key: str) -> GenerationError:
    code, message = _error_fields(body)
    code = code.lower()
    said = f" {name} said: {redact(message, key)}" if message else ""
    if code in _REFUSED_CODES:
        return GenerationError("content_refused", f"{name} refused this request under its content rules. Change the prompt and try again.")
    if status == 401 or code in ("invalid_api_key", "authentication", "authentication_error"):
        return GenerationError("invalid_credentials", f"{name} did not accept the saved API key. Check it in Settings.")
    if status == 402 or code in _CREDIT_CODES:
        return GenerationError("insufficient_credits", f"Your {name} account has no credit or quota left for this request. Check its billing page.")
    if code == "failed_precondition":
        return GenerationError("account_setup_needed", f"{name} needs something set up on your account first, such as billing.{said}")
    if status == 403:
        return GenerationError("not_permitted", f"This {name} API key is not allowed to do that. Check the key's permissions and your account's region.{said}")
    if status == 429:
        wait = headers.get("retry-after", "")
        return GenerationError("rate_limited", f"{name} is limiting requests. Try again {f'in {wait} seconds' if wait.isdigit() else 'in a minute'}.", not_started=True, retry_after=int(wait) if wait.isdigit() else None)
    if status == 404:
        return GenerationError("not_found", f"{name} could not find this model, voice, or result.{said}")
    if status >= 500:
        return GenerationError("provider_unavailable", f"{name} is not available right now (HTTP {status}). Try again later.", not_started=status == 503)
    return GenerationError("request_rejected", f"{name} rejected the request (HTTP {status}).{said}")


async def request(name: str, key: str, method: str, url: str, *, headers: dict[str, str], timeout: float = 60, limit: int = MAX_JSON_BYTES, **kwargs) -> bytes:
    """One request, sent once. A request that may already have been billed is never repeated automatically."""
    try:
        async with client() as http, http.stream(method, url, headers=headers, timeout=httpx.Timeout(timeout, connect=15), **kwargs) as response:
            body = bytearray()
            async for part in response.aiter_bytes():
                body += part
                if len(body) > limit:
                    raise GenerationError("response_too_large", f"{name} returned more data than expected, so the result was discarded.")
            if response.status_code >= 300:
                raise error_for(name, response.status_code, bytes(body), response.headers, key)
            return bytes(body)
    except (httpx.ConnectTimeout, httpx.ConnectError) as exc:
        raise GenerationError("provider_unreachable", f"{name} could not be reached. Check your internet connection.", not_started=True) from exc
    except httpx.TimeoutException as exc:
        raise GenerationError("timeout", f"{name} took too long to answer. The request may still have been charged; check your account before trying again.") from exc
    except httpx.HTTPError as exc:
        raise GenerationError("provider_unreachable", f"The connection to {name} failed. Check your internet connection.") from exc


async def request_json(name: str, key: str, method: str, url: str, **kwargs) -> dict:
    body = await request(name, key, method, url, **kwargs)
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise GenerationError("invalid_response", f"{name} returned an answer that could not be read.") from exc
    if not isinstance(data, dict):
        raise GenerationError("invalid_response", f"{name} returned an unexpected answer.")
    return data


async def poll(name: str, check: Callable[[], Awaitable[dict | None]], *, interval: float, limit: float) -> dict:
    """Ask for a result until there is one. Reading a status costs nothing, so brief failures are tolerated."""
    failures, clock = 0, asyncio.get_running_loop().time
    until = clock() + limit
    while clock() < until:
        try:
            result = await check()
            failures = 0
            if result is not None:
                return result
        except GenerationError as exc:
            if exc.code not in ("rate_limited", "provider_unavailable", "provider_unreachable", "timeout"):
                raise
            failures += 1
            if failures >= POLL_FAILURES:
                raise
        await asyncio.sleep(interval + failures * BACKOFF_SECONDS)
    raise GenerationError("timeout", f"{name} did not finish within {round(limit / 60)} minutes.")


def _public_https(url: str) -> httpx.URL:
    parsed = httpx.URL(url)
    try:
        address = ipaddress.ip_address(parsed.host)
    except ValueError:
        address = None
    if parsed.scheme != "https" or not parsed.host or address or parsed.host == "localhost" or parsed.host.endswith((".local", ".localhost", ".internal")):
        raise GenerationError("unsafe_download", "The provider returned a download address that is not allowed.")
    return parsed


async def download(name: str, url: str, target: Path, *, limit: int, key: str = "", key_header: dict[str, str] | None = None, key_host: str = "") -> None:
    """Stream a result to disk. The key goes only to the provider's own host, also after a redirect."""
    try:
        async with client() as http:
            for _ in range(5):
                address = _public_https(url)
                headers = key_header if key_header and address.host == key_host else {}
                async with http.stream("GET", address, headers=headers, timeout=httpx.Timeout(120, connect=15)) as response:
                    if response.status_code in (301, 302, 303, 307, 308) and "location" in response.headers:
                        url = urljoin(str(address), response.headers["location"])
                        continue
                    if response.status_code != 200:
                        if response.status_code in (403, 404, 410):
                            raise GenerationError("result_expired", f"The result is no longer available from {name}. Generate it again.")
                        raise error_for(name, response.status_code, b"", response.headers, key)
                    size = 0
                    with open(target, "wb") as file:
                        async for part in response.aiter_bytes():
                            size += len(part)
                            if size > limit:
                                raise GenerationError("response_too_large", f"{name} returned a larger file than expected, so it was discarded.")
                            file.write(part)
                    return
            raise GenerationError("invalid_response", f"{name} redirected the download too often.")
    except httpx.HTTPError as exc:
        raise GenerationError("download_failed", f"The result could not be downloaded from {name}. Check your connection.") from exc
