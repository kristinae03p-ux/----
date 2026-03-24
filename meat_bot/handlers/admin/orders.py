import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_all_orders, get_order, update_order_status,
    update_stock
)
from db.models import OrderStatus, PaymentMethod
from keyboards.admin_kb import order_management_kb
from filters.role_filter import IsAdmin

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)

ORDER_STATUS_TEXT = {
    "new": "🆕 Новый",
    "waiting_prepayment": "⏳ Ожидает предоплаты",
    "accepted": "✅ Принят",
    "assembling": "📦 Собирается",
    "delivering": "🚗 В доставке",
    "delivered": "✅ Доставлен",
    "paid_full": "💰 Оплачен полностью",
    "cancelled": "❌ Отменён",
    "overdue": "⚠️ Просрочена оплата",
}


def format_order(order) -> str:
    shop = order.shop
    items_text = "\n".join([
        f"• {i.product_name} — {i.weight} кг × {i.price}₽ = {i.subtotal:.0f}₽"
        for i in order.items
    ])
    method_text = {
        PaymentMethod.cash: f"💵 Наличные (предоплата 30% = {order.prepayment_amount:.0f}₽)",
        PaymentMethod.card: "💳 Перевод на карту (100%)",
        PaymentMethod.invoice: "🏦 Расчётный счёт",
    }.get(order.payment_method, "—")

    status = ORDER_STATUS_TEXT.get(order.status.value, order.status.value)
    text = (
        f"📋 <b>Заказ #{order.id}</b> — {status}\n\n"
        f"🏪 {shop.shop_name}\n"
        f"👤 {shop.contact_name}\n"
        f"📞 {shop.phone}\n"
        f"📍 {order.delivery_address}\n\n"
        f"Состав:\n{items_text}\n\n"
        f"💰 Итого: <b>{order.total_amount:.0f}₽</b>\n"
        f"💳 {method_text}\n"
        f"📅 Доставка: {order.delivery_date}, {order.delivery_time}\n"
    )
    if order.payment_method == PaymentMethod.invoice and order.payment_due_date:
        text += f"📆 Срок оплаты: {order.payment_due_date.strftime('%d.%m.%Y')}\n"
    if order.comment:
        text += f"💬 {order.comment}\n"
    return text


def orders_filter_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="🆕 Новые", callback_data="orders_filter_new")
    builder.button(text="⏳ Ожидают оплаты", callback_data="orders_filter_waiting_prepayment")
    builder.button(text="✅ Принятые", callback_data="orders_filter_accepted")
    builder.button(text="📦 Сборка", callback_data="orders_filter_assembling")
    builder.button(text="🚗 В доставке", callback_data="orders_filter_delivering")
    builder.button(text="📋 Все", callback_data="orders_filter_all")
    builder.adjust(2)
    return builder.as_markup()


@router.message(F.text == "📋 Заказы")
async def admin_orders(message: Message):
    await message.answer(
        "📋 <b>Заказы</b>\n\nВыберите фильтр:",
        reply_markup=orders_filter_kb()
    )


@router.callback_query(F.data.startswith("orders_filter_"))
async def show_orders_list(callback: CallbackQuery, session: AsyncSession):
    status_str = callback.data.replace("orders_filter_", "")

    status_map = {
        "new": OrderStatus.new,
        "waiting_prepayment": OrderStatus.waiting_prepayment,
        "accepted": OrderStatus.accepted,
        "assembling": OrderStatus.assembling,
        "delivering": OrderStatus.delivering,
        "all": None,
    }

    status = status_map.get(status_str)
    orders = await get_all_orders(session, status=status)

    if not orders:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="◀️ Назад", callback_data="orders_back")
        await callback.message.edit_text(
            "📋 Заказов не найдено.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for order in orders:
        status_icon = ORDER_STATUS_TEXT.get(order.status.value, "")
        shop_name = order.shop.shop_name if order.shop else "—"
        builder.button(
            text=f"#{order.id} {shop_name} — {order.total_amount:.0f}₽ {status_icon}",
            callback_data=f"admin_order_{order.id}"
        )
    builder.button(text="◀️ Назад", callback_data="orders_back")
    builder.adjust(1)

    await callback.message.edit_text(
        f"📋 Найдено заказов: <b>{len(orders)}</b>",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data == "orders_back")
async def orders_back(callback: CallbackQuery):
    await callback.message.edit_text(
        "📋 <b>Заказы</b>\n\nВыберите фильтр:",
        reply_markup=orders_filter_kb()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_order_"))
async def show_order_detail(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    has_screenshot = bool(order.prepayment_screenshot)
    text = format_order(order)

    await callback.message.edit_text(
        text,
        reply_markup=order_management_kb(order_id, has_screenshot=has_screenshot)
    )

    if has_screenshot:
        try:
            await callback.message.answer_photo(order.prepayment_screenshot,
                                                 caption="📸 Скриншот оплаты")
        except Exception:
            try:
                await callback.message.answer_document(order.prepayment_screenshot,
                                                        caption="📸 Скриншот оплаты")
            except Exception:
                pass

    await callback.answer()


@router.callback_query(F.data.startswith("confirm_prepay_"))
async def confirm_prepayment(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    await update_order_status(session, order_id, OrderStatus.accepted)

    # Считаем остаток для наличных
    if order.payment_method == PaymentMethod.cash:
        remainder = order.total_amount - order.prepayment_amount
        client_msg = (
            f"✅ <b>Предоплата подтверждена!</b>\n\n"
            f"Заказ <b>#{order_id}</b> принят в работу 📦\n\n"
            f"💵 Оплачено: <b>{order.prepayment_amount:.0f}₽</b>\n"
            f"💰 Остаток при получении: <b>{remainder:.0f}₽</b>\n\n"
            f"Мы сообщим когда заказ выедет к вам!"
        )
    else:
        client_msg = (
            f"✅ <b>Оплата подтверждена!</b>\n\n"
            f"Заказ <b>#{order_id}</b> принят в работу 📦\n"
            f"Мы сообщим когда заказ выедет к вам!"
        )

    try:
        await callback.bot.send_message(
            order.shop.user.telegram_id,
            client_msg
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления клиента: {e}")

    await callback.message.edit_text(
        f"✅ Оплата по заказу <b>#{order_id}</b> подтверждена!\n"
        f"Статус: Принят в работу",
        reply_markup=order_management_kb(order_id)
    )
    await callback.answer("✅ Оплата подтверждена!")


@router.callback_query(F.data.startswith("status_"))
async def change_order_status(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    order_id = int(parts[1])
    new_status_str = "_".join(parts[2:])

    status_map = {
        "assembling": OrderStatus.assembling,
        "delivering": OrderStatus.delivering,
        "delivered": OrderStatus.delivered,
        "paid_full": OrderStatus.paid_full,
        "cancelled": OrderStatus.cancelled,
    }

    new_status = status_map.get(new_status_str)
    if not new_status:
        await callback.answer("❌ Неизвестный статус", show_alert=True)
        return

    order = await get_order(session, order_id)
    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    # Отмена — возвращаем остатки
    if new_status == OrderStatus.cancelled:
        for item in order.items:
            await update_stock(
                session, item.product_id, item.weight, "return",
                order_id=order_id,
                comment=f"Отмена заказа #{order_id}"
            )

    await update_order_status(session, order_id, new_status)
    status_text = ORDER_STATUS_TEXT.get(new_status.value, new_status.value)

    # Сообщения клиенту
    client_messages = {
        OrderStatus.assembling: (
            f"📦 Заказ <b>#{order_id}</b> собирается!\n"
            f"Скоро передадим курьеру."
        ),
        OrderStatus.delivering: (
            f"🚗 Заказ <b>#{order_id}</b> в пути!\n"
            f"Курьер уже едет к вам."
        ),
        OrderStatus.delivered: (
            f"✅ Заказ <b>#{order_id}</b> доставлен!\n"
            f"Спасибо за заказ 🙏"
        ),
        OrderStatus.paid_full: (
            f"💰 Оплата по заказу <b>#{order_id}</b> получена полностью.\n"
            f"Спасибо!"
        ),
        OrderStatus.cancelled: (
            f"❌ Заказ <b>#{order_id}</b> отменён.\n"
            f"Если есть вопросы — свяжитесь с нами."
        ),
    }

    client_msg = client_messages.get(new_status)
    if client_msg:
        try:
            await callback.bot.send_message(
                order.shop.user.telegram_id,
                client_msg
            )
        except Exception as e:
            logger.error(f"Ошибка уведомления клиента: {e}")

    await callback.message.edit_text(
        f"✅ Статус заказа <b>#{order_id}</b> изменён:\n{status_text}",
        reply_markup=order_management_kb(order_id)
    )
    await callback.answer(f"Статус: {status_text}")

    from aiogram.types import BufferedInputFile

@router.callback_query(F.data.startswith("send_invoice_"))
async def send_invoice_pdf(callback: CallbackQuery, session: AsyncSession):
    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    from db.crud import get_all_settings
    settings = await get_all_settings(session)

    try:
        from utils.pdf_invoice import generate_invoice_pdf
        pdf_bytes = generate_invoice_pdf(order, settings)

        filename = f"invoice_{order_id}_{datetime.now().strftime('%d%m%Y')}.pdf"
        doc = BufferedInputFile(pdf_bytes, filename=filename)

        # Отправляем клиенту
        await callback.bot.send_document(
            order.shop.user.telegram_id,
            doc,
            caption=(
                f"📄 <b>Счёт на оплату №{order_id}</b>\n\n"
                f"Сумма: <b>{order.total_amount:.0f}₽</b>\n"
                f"Срок оплаты: <b>"
                f"{order.payment_due_date.strftime('%d.%m.%Y') if order.payment_due_date else '—'}"
                f"</b>\n\n"
                f"Оплатите по реквизитам в счёте."
            )
        )

        # Сохраняем file_id
        await callback.answer("✅ Счёт отправлен клиенту!", show_alert=True)
        await callback.message.answer(f"✅ Счёт по заказу #{order_id} отправлен!")

    except ImportError:
        await callback.answer(
            "❌ reportlab не установлен!\npip install reportlab",
            show_alert=True
        )
    except Exception as e:
        logger.error(f"Ошибка генерации PDF: {e}")
        await callback.answer(f"❌ Ошибка: {e}", show_alert=True)