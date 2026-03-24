import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import get_stats, get_top_products, get_top_shops, get_total_debt, get_all_products
from filters.role_filter import IsAdmin

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


def stats_period_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Сегодня", callback_data="stats_1")
    builder.button(text="📅 Неделя", callback_data="stats_7")
    builder.button(text="📅 Месяц", callback_data="stats_30")
    builder.button(text="📅 Квартал", callback_data="stats_90")
    builder.adjust(2)
    return builder.as_markup()


@router.message(F.text == "📈 Статистика")
async def admin_statistics(message: Message, session: AsyncSession):
    await message.answer(
        "📈 <b>Статистика</b>\n\nВыберите период:",
        reply_markup=stats_period_kb()
    )


@router.callback_query(F.data.startswith("stats_"))
async def show_stats(callback: CallbackQuery, session: AsyncSession):
    days = int(callback.data.split("_")[1])

    period_names = {1: "сегодня", 7: "за неделю", 30: "за месяц", 90: "за квартал"}
    period = period_names.get(days, f"за {days} дней")

    stats = await get_stats(session, days)
    top_products = await get_top_products(session, days, limit=5)
    top_shops = await get_top_shops(session, days, limit=5)
    total_debt = await get_total_debt(session)
    all_products = await get_all_products(session, only_active=True)

    text = (
        f"📈 <b>Статистика {period}:</b>\n\n"
        f"🛒 Заказов: <b>{stats['orders_count']}</b>\n"
        f"💰 Выручка: <b>{stats['revenue']:.0f}₽</b>\n"
        f"📊 Средний чек: <b>{stats['avg_check']:.0f}₽</b>\n\n"
    )

    if top_products:
        text += "🏆 <b>Топ товаров:</b>\n"
        for i, (name, weight, total) in enumerate(top_products, 1):
            text += f"{i}. {name} — {weight:.1f} кг — {total:.0f}₽\n"
        text += "\n"

    if top_shops:
        text += "🏆 <b>Топ клиентов:</b>\n"
        for i, (name, total) in enumerate(top_shops, 1):
            text += f"{i}. {name} — {total:.0f}₽\n"
        text += "\n"

    text += (
        f"──────────────────\n"
        f"💸 Дебиторка: <b>{total_debt:.0f}₽</b>\n"
        f"📦 Товаров на складе: <b>{len(all_products)}</b> позиций"
    )

    await callback.message.edit_text(text, reply_markup=stats_period_kb())
    await callback.answer()