import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from db.crud import (
    get_all_orders, get_order, update_order_status,
    get_all_shops, get_shop_orders, get_total_debt,
    get_overdue_orders, get_orders_due_tomorrow
)
from db.models import OrderStatus, PaymentMethod
from filters.role_filter import IsAdmin

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


def payments_main_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="🔴 Просроченные", callback_data="payments_overdue")
    builder.button(text="⏳ Текущие (в срок)", callback_data="payments_current")
    builder.button(text="📋 Все неоплаченные", callback_data="payments_all_unpaid")
    builder.button(text="✅ Отметить оплату", callback_data="payments_mark")
    builder.adjust(2)
    return builder.as_markup()


def format_order_debt(order) -> str:
    shop = order.shop
    now = datetime.now()
    days_left = None
    overdue_days = None

    if order.payment_due_date:
        diff = (order.payment_due_date - now).days
        if diff < 0:
            overdue_days = abs(diff)
        else:
            days_left = diff

    text = (
        f"🏪 <b>{shop.shop_name}</b>\n"
        f"📋 Заказ #{order.id} от {order.created_at.strftime('%d.%m.%Y')}\n"
        f"💰 Сумма: <b>{order.total_amount:.0f}₽</b>\n"
    )

    if order.payment_due_date:
        text += f"📆 Срок: {order.payment_due_date.strftime('%d.%m.%Y')}\n"
    if overdue_days is not None:
        text += f"🔴 Просрочено на: <b>{overdue_days} дн.</b>\n"
    elif days_left is not None:
        text += f"⏳ Осталось: <b>{days_left} дн.</b>\n"

    return text


@router.message(F.text == "💰 Оплаты")
async def admin_payments(message: Message, session: AsyncSession):
    total_debt = await get_total_debt(session)
    overdue = await get_overdue_orders(session)
    due_tomorrow = await get_orders_due_tomorrow(session)

    text = (
        f"💰 <b>Оплаты и задолженности</b>\n\n"
        f"💸 Общая дебиторка: <b>{total_debt:.0f}₽</b>\n"
        f"🔴 Просроченных: <b>{len(overdue)}</b>\n"
        f"⏰ Истекает завтра: <b>{len(due_tomorrow)}</b>\n"
    )
    await message.answer(text, reply_markup=payments_main_kb())


@router.callback_query(F.data == "payments_overdue")
async def show_overdue(callback: CallbackQuery, session: AsyncSession):
    orders = await get_overdue_orders(session)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if not orders:
        builder.button(text="◀️ Назад", callback_data="payments_back")
        await callback.message.edit_text(
            "✅ Просроченных оплат нет!",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    text = f"🔴 <b>Просроченные оплаты ({len(orders)}):</b>\n\n"
    for order in orders:
        text += format_order_debt(order) + "\n"
        builder.button(
            text=f"#{order.id} {order.shop.shop_name} — {order.total_amount:.0f}₽",
            callback_data=f"payment_detail_{order.id}"
        )

    builder.button(text="📤 Напомнить всем", callback_data="remind_all_overdue")
    builder.button(text="◀️ Назад", callback_data="payments_back")
    builder.adjust(1)

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "payments_current")
async def show_current(callback: CallbackQuery, session: AsyncSession):
    from sqlalchemy import select, and_
    from db.models import Order
    from sqlalchemy.orm import selectinload

    now = datetime.now()
    from datetime import timedelta
    week_later = now + timedelta(days=7)

    result = await session.execute(
        select(Order).where(
            and_(
                Order.payment_method == PaymentMethod.invoice,
                Order.status == OrderStatus.accepted,
                Order.payment_due_date >= now,
                Order.payment_due_date <= week_later
            )
        ).options(
            __import__('sqlalchemy.orm', fromlist=['selectinload']).selectinload(Order.shop)
            .__class__.__mro__[0]
        )
    )

    # Используем crud напрямую
    all_orders = await get_all_orders(session, status=OrderStatus.accepted)
    current_orders = [
        o for o in all_orders
        if o.payment_method == PaymentMethod.invoice
        and o.payment_due_date
        and o.payment_due_date >= now
        and o.payment_due_date <= week_later
    ]

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if not current_orders:
        builder.button(text="◀️ Назад", callback_data="payments_back")
        await callback.message.edit_text(
            "✅ Платежей в ближайшие 7 дней нет.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    text = f"⏳ <b>Текущие платежи (7 дней):</b>\n\n"
    for order in current_orders:
        text += format_order_debt(order) + "\n"
        builder.button(
            text=f"#{order.id} {order.shop.shop_name} — {order.total_amount:.0f}₽",
            callback_data=f"payment_detail_{order.id}"
        )

    builder.button(text="◀️ Назад", callback_data="payments_back")
    builder.adjust(1)

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "payments_all_unpaid")
async def show_all_unpaid(callback: CallbackQuery, session: AsyncSession):
    all_orders = await get_all_orders(session)
    unpaid = [
        o for o in all_orders
        if o.status in [OrderStatus.accepted, OrderStatus.overdue]
        and o.payment_method == PaymentMethod.invoice
    ]

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if not unpaid:
        builder.button(text="◀️ Назад", callback_data="payments_back")
        await callback.message.edit_text(
            "✅ Неоплаченных заказов нет!",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    text = f"📋 <b>Все неоплаченные ({len(unpaid)}):</b>\n\n"
    for order in unpaid:
        text += format_order_debt(order) + "\n"
        builder.button(
            text=f"#{order.id} {order.shop.shop_name} — {order.total_amount:.0f}₽",
            callback_data=f"payment_detail_{order.id}"
        )

    builder.button(text="◀️ Назад", callback_data="payments_back")
    builder.adjust(1)

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "payments_back")
async def payments_back(callback: CallbackQuery, session: AsyncSession):
    total_debt = await get_total_debt(session)
    overdue = await get_overdue_orders(session)
    due_tomorrow = await get_orders_due_tomorrow(session)

    text = (
        f"💰 <b>Оплаты и задолженности</b>\n\n"
        f"💸 Общая дебиторка: <b>{total_debt:.0f}₽</b>\n"
        f"🔴 Просроченных: <b>{len(overdue)}</b>\n"
        f"⏰ Истекает завтра: <b>{len(due_tomorrow)}</b>\n"
    )
    await callback.message.edit_text(text, reply_markup=payments_main_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("payment_detail_"))
async def payment_detail(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Отметить оплаченным", callback_data=f"mark_paid_{order_id}")
    builder.button(text="📤 Напомнить клиенту", callback_data=f"remind_client_{order_id}")
    builder.button(text="◀️ Назад", callback_data="payments_all_unpaid")
    builder.adjust(1)

    text = format_order_debt(order)
    items_text = "\n".join([
        f"• {i.product_name} — {i.weight} кг × {i.price}₽ = {i.subtotal:.0f}₽"
        for i in order.items
    ])
    text += f"\nСостав:\n{items_text}"

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("mark_paid_"))
async def mark_paid(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    await update_order_status(session, order_id, OrderStatus.paid_full)

    try:
        await callback.bot.send_message(
            order.shop.user.telegram_id,
            f"💰 <b>Оплата по заказу #{order_id} получена!</b>\n"
            f"Сумма: {order.total_amount:.0f}₽\n\n"
            f"Спасибо! 🙏"
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления: {e}")

    await callback.message.edit_text(
        f"✅ Заказ <b>#{order_id}</b> отмечен как оплаченный!\n"
        f"Сумма: {order.total_amount:.0f}₽"
    )
    await callback.answer("✅ Оплата зарегистрирована!")


@router.callback_query(F.data.startswith("remind_client_"))
async def remind_client(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
    now = datetime.now()
    is_overdue = order.payment_due_date and order.payment_due_date < now

    if is_overdue:
        msg = (
            f"⚠️ <b>Напоминание об оплате!</b>\n\n"
            f"Оплата по заказу <b>#{order_id}</b> просрочена.\n"
            f"Сумма: <b>{order.total_amount:.0f}₽</b>\n"
            f"Срок был: {due_date}\n\n"
            f"Пожалуйста, оплатите как можно скорее."
        )
    else:
        msg = (
            f"⏰ <b>Напоминание об оплате!</b>\n\n"
            f"Срок оплаты заказа <b>#{order_id}</b>: <b>{due_date}</b>\n"
            f"Сумма: <b>{order.total_amount:.0f}₽</b>\n\n"
            f"Пожалуйста, не забудьте оплатить вовремя."
        )

    try:
        await callback.bot.send_message(order.shop.user.telegram_id, msg)
        await callback.answer("✅ Напоминание отправлено!", show_alert=True)
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        await callback.answer("❌ Ошибка отправки", show_alert=True)


@router.callback_query(F.data == "remind_all_overdue")
async def remind_all_overdue(callback: CallbackQuery, session: AsyncSession):
    orders = await get_overdue_orders(session)
    sent = 0

    for order in orders:
        due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
        try:
            await callback.bot.send_message(
                order.shop.user.telegram_id,
                f"⚠️ <b>Просроченная оплата!</b>\n\n"
                f"Заказ <b>#{order.id}</b>\n"
                f"Сумма: <b>{order.total_amount:.0f}₽</b>\n"
                f"Срок был: {due_date}\n\n"
                f"Пожалуйста, оплатите задолженность."
            )
            sent += 1
        except Exception as e:
            logger.error(f"Ошибка: {e}")

    await callback.answer(
        f"✅ Напоминания отправлены: {sent} из {len(orders)}",
        show_alert=True
    )


@router.callback_query(F.data == "payments_mark")
async def payments_mark(callback: CallbackQuery, session: AsyncSession):
    all_orders = await get_all_orders(session)
    unpaid = [
        o for o in all_orders
        if o.status in [OrderStatus.accepted, OrderStatus.overdue]
        and o.payment_method == PaymentMethod.invoice
    ]

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if not unpaid:
        builder.button(text="◀️ Назад", callback_data="payments_back")
        await callback.message.edit_text(
            "✅ Неоплаченных заказов нет!",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    for order in unpaid:
        builder.button(
            text=f"#{order.id} {order.shop.shop_name} — {order.total_amount:.0f}₽",
            callback_data=f"mark_paid_{order.id}"
        )
    builder.button(text="◀️ Назад", callback_data="payments_back")
    builder.adjust(1)

    await callback.message.edit_text(
        "✅ Выберите заказ для отметки оплаты:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()