from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text
from db.models import Base, Settings
from config import DB_PATH
import logging

logger = logging.getLogger(__name__)

# Движок SQLite
engine = create_async_engine(
    f"sqlite+aiosqlite:///{DB_PATH}",
    echo=False,
)

# Фабрика сессий
async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def create_tables():
    """Создать все таблицы"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("✅ Таблицы созданы")
    await init_settings()


async def init_settings():
    """Заполнить настройки по умолчанию если их нет"""
    async with async_session() as session:
        defaults = [
            ("card_number", "1234 5678 9012 3456", "Номер карты для оплаты"),
            ("card_holder", "Иванов И.И.", "Владелец карты"),
            ("card_bank", "Сбербанк", "Название банка"),
            ("min_order_amount", "3000", "Минимальная сумма заказа (₽)"),
            ("prepayment_percent", "30", "Процент предоплаты при наличных"),
            ("payment_delay_days", "7", "Дней отсрочки для расчётного счёта"),
            ("low_stock_threshold", "5", "Порог низкого остатка (кг)"),
            ("company_name", "Вяленое мясо", "Название компании"),
            ("company_phone", "+7 999 000-00-00", "Телефон компании"),
            ("company_address", "г. Город, ул. Улица, 1", "Адрес компании"),
        ]

        for key, value, description in defaults:
            exists = await session.execute(
                text("SELECT id FROM settings WHERE key = :key"),
                {"key": key}
            )
            if not exists.fetchone():
                session.add(Settings(key=key, value=value, description=description))

        await session.commit()
    logger.info("✅ Настройки инициализированы")


async def get_session() -> AsyncSession:
    """Получить сессию БД"""
    async with async_session() as session:
        yield session