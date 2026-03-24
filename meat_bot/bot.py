import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN, SUPER_ADMIN_ID
from db.database import create_tables, async_session
from db.crud import get_or_create_user, set_user_role
from db.models import UserRole
from middlewares.db import DatabaseMiddleware
from middlewares.role import RoleMiddleware

from handlers.client import start, catalog, cart, orders, payments as client_payments
from handlers.admin import (
    menu, products, orders as admin_orders,
    warehouse, clients, payments as admin_payments,
    broadcast, statistics, export
)
from handlers.admin.menu import init_default_settings
from utils.scheduler import setup_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


async def main():
    await create_tables()

    async with async_session() as session:
        user = await get_or_create_user(session, SUPER_ADMIN_ID)
        if user.role != UserRole.super_admin:
            await set_user_role(session, SUPER_ADMIN_ID, UserRole.super_admin)
            logger.info(f"✅ Супер-админ назначен: {SUPER_ADMIN_ID}")

        await init_default_settings(session)
        logger.info("✅ Настройки инициализированы")

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )

    dp = Dispatcher(storage=MemoryStorage())

    dp.message.middleware(DatabaseMiddleware())
    dp.callback_query.middleware(DatabaseMiddleware())
    dp.message.middleware(RoleMiddleware())
    dp.callback_query.middleware(RoleMiddleware())

    dp.include_router(start.router)
    dp.include_router(catalog.router)
    dp.include_router(cart.router)
    dp.include_router(orders.router)
    dp.include_router(client_payments.router)

    dp.include_router(menu.router)
    dp.include_router(products.router)
    dp.include_router(admin_orders.router)
    dp.include_router(warehouse.router)
    dp.include_router(clients.router)
    dp.include_router(admin_payments.router)
    dp.include_router(broadcast.router)
    dp.include_router(statistics.router)
    dp.include_router(export.router)

    from db.database import async_session as session_factory
    scheduler = setup_scheduler(bot, session_factory)
    scheduler.start()
    logger.info("✅ Планировщик запущен!")

    logger.info("🚀 Бот запущен!")
    await bot.delete_webhook(drop_pending_updates=True)

    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        logger.info("🛑 Планировщик остановлен")


if __name__ == "__main__":
    asyncio.run(main())