#main.py
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI

from .routes import router
from .registry import load_model_map
from .proxy import start_client, stop_client

DEPLOY_MAP_PATH = os.getenv("DEPLOY_MAP_PATH", "./deploy-map.json")
MODEL_TIMEOUT_S = float(os.getenv("MODEL_TIMEOUT_S", "180"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup: load once, keep in memory
    app.state.model_map = load_model_map(DEPLOY_MAP_PATH)
    print(app.state.model_map)


    # one shared http client for calling backends
    start_client(timeout_s=MODEL_TIMEOUT_S)

    models_count = len(app.state.model_map)
    backends_count = sum(len(urls) for urls in app.state.model_map.values())
    print(f"Loaded deploy-map: {models_count} models, {backends_count} backend urls")

    try:
        yield
    finally:
        # shutdown
        await stop_client()


def create_app() -> FastAPI:
    app = FastAPI(title="Model Gateway", lifespan=lifespan)
    app.include_router(router)
    return app


app = create_app()

