#routes.py
from __future__ import annotations
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict

from .registry import normalize_model_name
from .proxy import post_json, stream_sse

router = APIRouter()

class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[dict[str, Any]]
    model_config = ConfigDict(extra="allow")

@router.get("/health")
def health() -> Response:
    return Response(status_code=200)

@router.post("/chat/completions")
async def chat_completions(body: ChatCompletionRequest, request: Request):
    payload = body.model_dump()
    model_name = payload["model"]
    key = normalize_model_name(model_name)

    # NOTE: model_map values are now list[dict] with {"url":..., "weight":...}
    model_map = request.app.state.model_map
    backends = model_map.get(key)

    if not backends:
        # as you said: if no model, send 404
        raise HTTPException(status_code=404, detail={"error": "Unknown model", "requested_model": model_name})

    # pick least-used (sorted by weight), then increment
    backends.sort(key=lambda b: (int(b.get("weight", 0)), int(b.get("order", 0))))
    picked_backend = backends[0]
    picked_backend["weight"] = int(picked_backend.get("weight", 0)) + 1
    print("LB state:", backends)
    
    base_url = str(picked_backend["url"])
    print(f"[LB] picked={base_url}"f"weights={[ (b['url'], b['weight']) for b in backends ]}")

    req_id = request.headers.get("x-request-id", "-")
    print(
        f"[GW] model={model_name} -> {base_url} "
        f"weight={picked_backend['weight']} backends={len(backends)} "
        f"stream={payload.get('stream', False)} req_id={req_id}"
    )

    dbg_headers = {"X-Gateway-Backend": base_url}

    # STREAM path
    if payload.get("stream") is True:
        status_code, byte_iter = await stream_sse(
            base_url=base_url,
            path="/chat/completions",
            payload=payload,
            headers=dict(request.headers),
        )
        return StreamingResponse(
            byte_iter,
            status_code=status_code,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                **dbg_headers,
            },
        )

    # NORMAL path
    status_code, data = await post_json(
        base_url=base_url,
        path="/chat/completions",
        payload=payload,
        headers=dict(request.headers),
    )

    if isinstance(data, (dict, list)):
        return JSONResponse(status_code=status_code, content=data, headers=dbg_headers)
    return PlainTextResponse(status_code=status_code, content=str(data), headers=dbg_headers)
