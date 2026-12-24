from aiogram import Router

from . import (
    activity,
    files,
    github,
    habits,
    home,
    integrations,
    plan,
    prayers,
    projects,
    reports,
    review,
    settings,
    tasks,
)

MODULES = (
    home,
    plan,
    review,
    tasks,
    habits,
    prayers,
    github,
    projects,
    activity,
    reports,
    integrations,
    files,
    settings,
)


def create_router() -> Router:
    router = Router()
    for module in MODULES:
        router.include_router(module.create_router())
    return router
