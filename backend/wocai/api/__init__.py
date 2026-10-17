from fastapi import APIRouter
from pydantic import BaseModel

from wocai.api import (
    assistant,
    config,
    environment,
    files,
    graph,
    history,
    me,
    objects,
    projects,
    runs,
    runtime,
    transfer,
)

router = APIRouter()
router.include_router(projects.router)
router.include_router(objects.router)
router.include_router(files.router)
router.include_router(graph.router)
router.include_router(config.router)
router.include_router(me.router)
router.include_router(runs.router)
router.include_router(assistant.router)
router.include_router(history.router)
router.include_router(runtime.router)
router.include_router(environment.router)
router.include_router(transfer.router)


class HealthView(BaseModel):
    status: str


@router.get("/health")
async def health() -> HealthView:
    return HealthView(status="ok")
