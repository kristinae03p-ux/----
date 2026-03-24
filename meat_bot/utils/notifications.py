import logging
from datetime import datetime
from aiogram import Bot
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_overdue_orders, get_orders_due_tomorrow,
    get_low_stock_products, get_all_admins,
    update_order_status
)
from db.models import OrderStatus

logger = logging.getLogger(__name__)


async def check_overdue_payments(bot: Bot, session: AsyncSession):
    """Проверяет просроченные оплаты и уведомляет"""
    orders = await get_overdue_orders(session)

    for order in orders:
        # Меняем статус на overdue если ещё не поставлен
        if order.status == OrderStatus.accepted:
            await update_order_status(session, order.id, OrderStatus.overdue)
            logger.info(f"⚠️ Заказ #{order.id} помечен как просроченный")

        # Уведомляем клиента
        due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
        try:
            await bot.send_message(
                order.shop.user.telegram_id,
                f"⚠️ <b>Просроченная оплата!</b>\n\n"
                f"Заказ <b>#{order.id}</b> на сумму <b>{order.total_amount:.0f}₽</b>\n"
                f"Срок оплаты истёк: {due_date}\n\n"
                f"Пожалуйста, оплатите задолженность как можно скорее.\n"
                f"Для оплаты по расчётному счёту свяжитесь с менеджером."
            )
        except Exception as e:
            logger.error(f"Ошибка уведомления клиента {order.shop.user.telegram_id}: {e}")

        # Уведомляем всех админов
        admins = await get_all_admins(session)
        for admin in admins:
            try:
                await bot.send_message(
                    admin.telegram_id,
                    f"🔴 <b>Просрочка!</b>\n\n"
                    f"Магазин: <b>{order.shop.shop_name}</b>\n"
                    f"Заказ: <b>#{order.id}</b>\n"
                    f"Сумма: <b>{order.total_amount:.0f}₽</b>\n"
                    f"Срок был: {due_date}\n"
                    f"📞 {order.shop.phone}"
                )
            except Exception as e:
                logger.error(f"Ошибка уведомления админа {admin.telegram_id}: {e}")


async def check_due_tomorrow(bot: Bot, session: AsyncSession):
    """Напоминает клиентам у кого оплата завтра"""
    orders = await get_orders_due_tomorrow(session)

    for order in orders:
        due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
        try:
            await bot.send_message(
                order.shop.user.telegram_id,
                f"⏰ <b>Напоминание об оплате!</b>\n\n"
                f"Срок оплаты заказа <b>#{order.id}</b> истекает завтра — <b>{due_date}</b>\n"
                f"Сумма: <b>{order.total_amount:.0f}₽</b>\n\n"
                f"Пожалуйста, не забудьте оплатить вовремя."
            )
            logger.info(f"⏰ Напоминание отправлено клиенту {order.shop.user.telegram_id}")
        except Exception as e:
            logger.error(f"Ошибка напоминания клиенту {order.shop.user.telegram_id}: {e}")


async def check_low_stock(bot: Bot, session: AsyncSession):
    """Уведомляет админов о низком остатке"""
    products = await get_low_stock_products(session)
    if not products:
        return

    admins = await get_all_admins(session)
    text = "⚠️ <b>Внимание! Низкий остаток:</b>\n\n"
    for p in products:
        icon = "❌" if p.stock <= 0 else "⚠️"
        text += f"{icon} {p.name}: <b>{p.stock} кг</b> (порог: {p.low_stock_threshold} кг)\n"

    for admin in admins:
        try:
            await bot.send_message(admin.telegram_id, text)
            logger.info(f"⚠️ Уведомление о низком остатке отправлено админу {admin.telegram_id}")
        except Exception as e:
            logger.error(f"Ошибка уведомления админа {admin.telegram_id}: {e}")