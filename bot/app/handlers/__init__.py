from aiogram import Router

from . import activity, github, habits, home, integrations, plan, prayers, projects, reports, review, settings, tasks


def create_router() -> Router:
    router = Router()
    modules = (home, plan, review, tasks, habits, prayers, github, projects, activity, reports, settings, integrations)
    for module in modules:
        router.include_router(module.create_router())
    return router
