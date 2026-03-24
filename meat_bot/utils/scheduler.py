import logging
from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import async_sessionmaker

from utils.notifications import (
    check_overdue_payments,
    check_due_tomorrow,
    check_low_stock
)

logger = logging.getLogger(__name__)


async def run_overdue_check(bot: Bot, session_factory: async_sessionmaker):
    async with session_factory() as session:
        await check_overdue_payments(bot, session)


async def run_due_tomorrow_check(bot: Bot, session_factory: async_sessionmaker):
    async with session_factory() as session:
        await check_due_tomorrow(bot, session)


async def run_low_stock_check(bot: Bot, session_factory: async_sessionmaker):
    async with session_factory() as session:
        await check_low_stock(bot, session)


def setup_scheduler(bot: Bot, session_factory: async_sessionmaker) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")

    # Каждый день в 9:00 — проверка просрочек
    scheduler.add_job(
        run_overdue_check,
        trigger="cron",
        hour=9,
        minute=0,
        kwargs={"bot": bot, "session_factory": session_factory},
        id="overdue_check"
    )

    # Каждый день в 10:00 — напоминания (срок завтра)
    scheduler.add_job(
        run_due_tomorrow_check,
        trigger="cron",
        hour=10,
        minute=0,
        kwargs={"bot": bot, "session_factory": session_factory},
        id="due_tomorrow_check"
    )

    # Каждый день в 8:00 — проверка остатков
    scheduler.add_job(
        run_low_stock_check,
        trigger="cron",
        hour=8,
        minute=0,
        kwargs={"bot": bot, "session_factory": session_factory},
        id="low_stock_check"
    )

    logger.info("✅ Планировщик настроен!")
    return scheduler