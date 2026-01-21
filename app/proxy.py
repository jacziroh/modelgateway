#proxy.py
from __future__ import annotations
from typing import Any, AsyncIterator
import httpx

HOP_BY_HOP_HEADERS = frozenset({
    "host","content-length","connection","keep-alive","proxy-authenticate",
    "proxy-authorization","te","trailer","transfer-encoding","upgrade",
})

_client: httpx.AsyncClient | None = None

def start_client(timeout_s: float = 180.0) -> None:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=timeout_s, follow_redirects=False)

async def stop_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None

def _get_client() -> httpx.AsyncClient:
    if _client is None:
        start_client()
    return _client  # type: ignore[return-value]

def filter_headers(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() not in HOP_BY_HOP_HEADERS}

async def post_json(
    base_url: str,
    path: str,
    payload: dict,
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    url = f"{base_url}{path}"
    print(f"[proxy] POST {url}")
    client = _get_client()
    safe_headers = filter_headers(headers or {})

    try:
        resp = await client.post(url, json=payload, headers=safe_headers)
    except httpx.RequestError as ex:
        return 502, f"backend_unreachable: {ex}"

    ct = (resp.headers.get("content-type") or "").lower()
    if "application/json" in ct:
        try:
            return resp.status_code, resp.json()
        except ValueError:
            return resp.status_code, resp.text

    return resp.status_code, resp.text


async def stream_sse(
    base_url: str,
    path: str,
    payload: dict,
    headers: dict[str, str] | None = None,
) -> tuple[int, AsyncIterator[bytes]]:
    url = f"{base_url}{path}"
    [print(f"[proxy] STREAM {url}")]
    client = _get_client()
    safe_headers = filter_headers(headers or {})
    safe_headers.setdefault("accept", "text/event-stream")

    try:
        cm = client.stream("POST", url, json=payload, headers=safe_headers)
        resp = await cm.__aenter__()
    except httpx.RequestError as ex:
        msg = str(ex)

        async def err_stream() -> AsyncIterator[bytes]:
            # send one SSE error + DONE so clients don’t hang
            yield f'data: {{"error":"backend_unreachable","detail":{msg!r}}}\n\n'.encode()
            yield b"data: [DONE]\n\n"

        return 502, err_stream()

    async def gen() -> AsyncIterator[bytes]:
        try:
            async for chunk in resp.aiter_raw():
                if chunk:
                    yield chunk
        finally:
            await cm.__aexit__(None, None, None)

    return resp.status_code, gen()
