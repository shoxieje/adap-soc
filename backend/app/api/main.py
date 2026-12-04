from fastapi import APIRouter

from app.api.routes import (
    bank,
    captures,
    cases,
    chat,
    demo,
    images,
    login,
    network,
    onboarding,
    pipeline,
    private,
    replay,
    review_live,
    system,
    traces,
    users,
    utils,
)
from app.core.config import settings

api_router = APIRouter()
api_router.include_router(login.router)
api_router.include_router(users.router)
api_router.include_router(utils.router)
api_router.include_router(captures.router)
api_router.include_router(images.router)
api_router.include_router(replay.router)
api_router.include_router(pipeline.router)
api_router.include_router(cases.router)
api_router.include_router(chat.router)
api_router.include_router(demo.router)
api_router.include_router(onboarding.router)
api_router.include_router(review_live.router)
api_router.include_router(bank.router)
api_router.include_router(network.router)
api_router.include_router(traces.router)
api_router.include_router(system.router)


if settings.FASTAPI_ENV == "development":
    api_router.include_router(private.router)
