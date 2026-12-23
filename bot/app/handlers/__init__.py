from aiogram import Router

from . import activity, github, habits, home, plan, prayers, projects, reports, review, settings, tasks


def create_router() -> Router:
    router = Router()
    for module in (home, plan, review, tasks, habits, prayers, github, projects, activity, reports, settings):
        router.include_router(module.create_router())
    return router
