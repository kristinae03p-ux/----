import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from db.crud import (
    get_cart, clear_cart, get_shop_by_user,
    create_order, get_shop_orders, get_setting,
    get_all_admins, update_stock, get_order,
    set_payment_screenshot
)
from db.models import UserRole, PaymentMethod, OrderStatus
from keyboards.client_kb import (
    delivery_date_kb, delivery_time_kb, payment_method_kb,
    confirm_order_kb, send_payment_proof_kb,
    main_menu_kb, main_menu_with_admin_kb, skip_kb
)
from keyboards.admin_kb import order_management_kb
from states.order import OrderStates

router = Router()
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


def get_menu(user):
    if user.role in [UserRole.admin, UserRole.super_admin]:
        return main_menu_with_admin_kb()
    return main_menu_kb()


# ========== ШАГ 1 — СТАРТ ==========

@router.callback_query(F.data == "checkout")
async def checkout_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    cart = await get_cart(session, callback.from_user.id)
    if not cart:
        await callback.answer("🛒 Корзина пуста!", show_alert=True)
        return

    min_order = float(await get_setting(session, "min_order_amount") or 3000)
    total = sum(i.weight * i.product.price for i in cart)

    if total < min_order:
        await callback.answer(
            f"⚠️ Минимальный заказ {min_order:.0f}₽. Сейчас: {total:.0f}₽",
            show_alert=True
        )
        return

    shop = await get_shop_by_user(session, callback.from_user.id)
    await state.update_data(delivery_address=shop.address)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ Использовать: {shop.address}", callback_data="use_saved_address")
    builder.button(text="✏️ Ввести другой адрес", callback_data="enter_new_address")
    builder.adjust(1)

    await callback.message.answer(
        f"📦 <b>Оформление заказа</b>\n\n"
        f"Шаг 1/4 — Адрес доставки\n\n"
        f"Сохранённый адрес:\n<b>{shop.address}</b>",
        reply_markup=builder.as_markup()
    )
    await state.set_state(OrderStates.address)
    await callback.answer()


# ========== АДРЕС ==========

@router.callback_query(F.data == "use_saved_address", OrderStates.address)
async def use_saved_address(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Шаг 2/4 — Выберите дату доставки:",
        reply_markup=delivery_date_kb()
    )
    await state.set_state(OrderStates.delivery_date)
    await callback.answer()


@router.callback_query(F.data == "enter_new_address", OrderStates.address)
async def enter_new_address(callback: CallbackQuery):
    await callback.message.answer("✏️ Введите новый адрес доставки:")
    await callback.answer()


@router.message(OrderStates.address)
async def save_address(message: Message, state: FSMContext):
    await state.update_data(delivery_address=message.text)
    await message.answer(
        "Шаг 2/4 — Выберите дату доставки:",
        reply_markup=delivery_date_kb()
    )
    await state.set_state(OrderStates.delivery_date)


# ========== ДАТА ==========

@router.callback_query(F.data == "date_custom", OrderStates.delivery_date)
async def date_custom(callback: CallbackQuery):
    await callback.message.answer(
        "📅 Введите дату в формате ДД.ММ.ГГГГ\nНапример: 25.03.2026"
    )
    await callback.answer()


@router.callback_query(F.data.startswith("date_"), OrderStates.delivery_date)
async def select_date(callback: CallbackQuery, state: FSMContext):
    date = callback.data.replace("date_", "")
    await state.update_data(delivery_date=date)
    await callback.message.answer(
        "Шаг 3/4 — Выберите время доставки:",
        reply_markup=delivery_time_kb(selected_date=date)
    )
    await state.set_state(OrderStates.delivery_time)
    await callback.answer()


@router.message(OrderStates.delivery_date)
async def save_custom_date(message: Message, state: FSMContext):
    try:
        datetime.strptime(message.text, "%d.%m.%Y")
    except ValueError:
        await message.answer("❌ Неверный формат. Пример: 25.03.2026")
        return
    await state.update_data(delivery_date=message.text)
    await message.answer(
        "Шаг 3/4 — Выберите время доставки:",
        reply_markup=delivery_time_kb(selected_date=message.text)
    )
    await state.set_state(OrderStates.delivery_time)


# ========== ВРЕМЯ ==========

@router.callback_query(F.data == "no_slots")
async def no_slots(callback: CallbackQuery):
    await callback.answer(
        "⚠️ На сегодня все слоты прошли. Выберите другую дату.",
        show_alert=True
    )


@router.callback_query(F.data == "back_to_date", OrderStates.delivery_time)
async def back_to_date(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "Шаг 2/4 — Выберите дату доставки:",
        reply_markup=delivery_date_kb()
    )
    await state.set_state(OrderStates.delivery_date)
    await callback.answer()


@router.callback_query(F.data.startswith("time_"), OrderStates.delivery_time)
async def select_time(callback: CallbackQuery, state: FSMContext):
    time_slot = callback.data.replace("time_", "")
    await state.update_data(delivery_time=time_slot)
    await callback.message.answer(
        "Шаг 4/4 — Выберите способ оплаты:",
        reply_markup=payment_method_kb()
    )
    await state.set_state(OrderStates.payment_method)
    await callback.answer()


# ========== СПОСОБ ОПЛАТЫ ==========

@router.callback_query(F.data.startswith("pay_"), OrderStates.payment_method)
async def select_payment(callback: CallbackQuery, state: FSMContext):
    method_map = {
        "pay_cash": PaymentMethod.cash,
        "pay_card": PaymentMethod.card,
        "pay_invoice": PaymentMethod.invoice,
    }
    method = method_map.get(callback.data)
    await state.update_data(payment_method=method)
    await callback.message.answer(
        "💬 Комментарий к заказу (необязательно):",
        reply_markup=skip_kb()
    )
    await state.set_state(OrderStates.comment)
    await callback.answer()


# ========== КОММЕНТАРИЙ ==========

@router.message(OrderStates.comment)
async def save_comment(message: Message, state: FSMContext, session: AsyncSession):
    comment = None if message.text == "Пропустить ➡️" else message.text
    await state.update_data(comment=comment)
    await show_order_confirm(message, state, session)


@router.callback_query(F.data == "skip", OrderStates.comment)
async def skip_comment(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await state.update_data(comment=None)
    await show_order_confirm(callback.message, state, session)
    await callback.answer()


# ========== СВОДКА ==========

async def show_order_confirm(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    cart = await get_cart(session, message.chat.id)
    total = sum(i.weight * i.product.price for i in cart)

    method_text = {
        PaymentMethod.cash: "💵 Наличные (предоплата 30%)",
        PaymentMethod.card: "💳 Перевод на карту (100%)",
        PaymentMethod.invoice: "🏦 Расчётный счёт (отсрочка 7 дней)",
    }.get(data['payment_method'], "—")

    text = "📋 <b>Подтвердите заказ:</b>\n\n"
    for item in cart:
        subtotal = item.weight * item.product.price
        text += f"• {item.product.name} — {item.weight} кг × {item.product.price}₽ = {subtotal:.0f}₽\n"

    text += (
        f"\n──────────────────\n"
        f"💰 Итого: <b>{total:.0f}₽</b>\n\n"
        f"📍 Адрес: {data['delivery_address']}\n"
        f"📅 Дата: {data['delivery_date']}\n"
        f"🕐 Время: {data['delivery_time']}\n"
        f"💳 Оплата: {method_text}\n"
    )
    if data.get('comment'):
        text += f"💬 Комментарий: {data['comment']}\n"

    await message.answer(text, reply_markup=confirm_order_kb())
    await state.set_state(OrderStates.confirm)


# ========== ОФОРМИТЬ ЗАКАЗ ==========

@router.callback_query(F.data == "order_confirm", OrderStates.confirm)
async def confirm_order(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    cart = await get_cart(session, callback.from_user.id)
    shop = await get_shop_by_user(session, callback.from_user.id)

    items = [{
        'product_id': item.product_id,
        'name': item.product.name,
        'price': item.product.price,
        'weight': item.weight,
    } for item in cart]

    order = await create_order(
        session=session,
        shop_id=shop.id,
        items=items,
        payment_method=data['payment_method'],
        delivery_address=data['delivery_address'],
        delivery_date=data['delivery_date'],
        delivery_time=data['delivery_time'],
        comment=data.get('comment')
    )

    for item in cart:
        await update_stock(
            session, item.product_id, item.weight, "outcome",
            order_id=order.id, comment=f"Заказ #{order.id}"
        )

    await clear_cart(session, callback.from_user.id)
    await state.clear()

    card_number = await get_setting(session, "card_number")
    card_holder = await get_setting(session, "card_holder")
    card_bank = await get_setting(session, "card_bank")

    # Р/С — сразу к админу
    if order.payment_method == PaymentMethod.invoice:
        due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
        await callback.message.answer(
            f"✅ Заказ <b>#{order.id}</b> принят в работу!\n\n"
            f"🏦 Счёт на оплату будет отправлен в течение 30 минут.\n"
            f"Сумма: <b>{order.total_amount:.0f}₽</b>\n"
            f"Оплатите до: <b>{due_date}</b>"
        )
        await _notify_admins_invoice(callback.message, session, order, shop)

    # Наличные — ждём скриншот 30%
    elif order.payment_method == PaymentMethod.cash:
        prepay = order.prepayment_amount
        await callback.message.answer(
            f"✅ Заказ <b>#{order.id}</b> создан!\n\n"
            f"⚠️ Требуется предоплата <b>30%</b> для подтверждения\n\n"
            f"Сумма заказа: <b>{order.total_amount:.0f}₽</b>\n"
            f"Предоплата: <b>{prepay:.0f}₽</b>\n\n"
            f"💳 Переведите <b>{prepay:.0f}₽</b>:\n"
            f"<b>{card_bank}</b>: <code>{card_number}</code>\n"
            f"Получатель: {card_holder}\n\n"
            f"После перевода нажмите кнопку 👇",
            reply_markup=send_payment_proof_kb(order.id)
        )

    # Карта — ждём скриншот 100%
    elif order.payment_method == PaymentMethod.card:
        await callback.message.answer(
            f"✅ Заказ <b>#{order.id}</b> создан!\n\n"
            f"💳 Переведите <b>{order.total_amount:.0f}₽</b>:\n"
            f"<b>{card_bank}</b>: <code>{card_number}</code>\n"
            f"Получатель: {card_holder}\n\n"
            f"После перевода нажмите кнопку 👇",
            reply_markup=send_payment_proof_kb(order.id)
        )

    await callback.answer()


# ========== СКРИНШОТ ==========

@router.callback_query(F.data.startswith("send_proof_"))
async def request_screenshot(callback: CallbackQuery, state: FSMContext):
    order_id = int(callback.data.split("_")[2])
    await state.update_data(proof_order_id=order_id)
    await state.set_state(OrderStates.waiting_screenshot)
    await callback.message.answer("📸 Отправьте фото или скриншот чека:")
    await callback.answer()


@router.message(OrderStates.waiting_screenshot, F.photo | F.document)
async def receive_screenshot(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    order_id = data.get('proof_order_id')
    logger.info(f"📸 Скриншот получен! order_id={order_id}, user={message.from_user.id}")

    if not order_id:
        await message.answer("❌ Ошибка — не найден номер заказа. Напишите /start и попробуйте снова.")
        await state.clear()
        return

    await state.clear()

    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    await set_payment_screenshot(session, order_id, file_id)

    order = await get_order(session, order_id)
    if not order:
        logger.error(f"❌ Заказ #{order_id} не найден в БД!")
        await message.answer("❌ Заказ не найден. Обратитесь к администратору.")
        return

    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        logger.error(f"❌ Магазин не найден для user={message.from_user.id}")
        await message.answer("❌ Ошибка. Обратитесь к администратору.")
        return

    await message.answer(
        f"✅ Скриншот получен!\n\n"
        f"Заказ <b>#{order_id}</b> отправлен администратору на проверку.\n"
        f"После подтверждения оплаты — заказ уйдёт в сборку 📦"
    )

    admins = await get_all_admins(session)
    logger.info(f"👥 Найдено админов: {len(admins)}")

    items_text = "\n".join([
        f"• {i.product_name} — {i.weight} кг × {i.price}₽ = {i.subtotal:.0f}₽"
        for i in order.items
    ])

    method_text = {
        PaymentMethod.cash: f"💵 Наличные — предоплата 30% ({order.prepayment_amount:.0f}₽)",
        PaymentMethod.card: f"💳 Перевод на карту (100% — {order.total_amount:.0f}₽)",
    }.get(order.payment_method, "—")

    admin_text = (
        f"💰 <b>Заказ #{order_id} — скриншот оплаты!</b>\n\n"
        f"🏪 {shop.shop_name}\n"
        f"👤 {shop.contact_name}\n"
        f"📞 {shop.phone}\n"
        f"📍 {order.delivery_address}\n\n"
        f"Состав:\n{items_text}\n\n"
        f"💰 Итого: <b>{order.total_amount:.0f}₽</b>\n"
        f"💳 {method_text}\n"
        f"📅 Доставка: {order.delivery_date}, {order.delivery_time}\n"
    )
    if order.comment:
        admin_text += f"💬 {order.comment}\n"

    for admin in admins:
        try:
            logger.info(f"📤 Отправка админу {admin.telegram_id}...")
            await message.bot.send_message(
                admin.telegram_id,
                admin_text,
                reply_markup=order_management_kb(order.id, has_screenshot=True)
            )
            if message.photo:
                await message.bot.send_photo(admin.telegram_id, file_id)
            else:
                await message.bot.send_document(admin.telegram_id, file_id)
            logger.info(f"✅ Успешно отправлено админу {admin.telegram_id}")
        except Exception as e:
            logger.error(f"❌ Ошибка отправки админу {admin.telegram_id}: {e}")


@router.message(OrderStates.waiting_screenshot)
async def wrong_screenshot(message: Message):
    await message.answer(
        "❌ Нужно отправить фото или скриншот!\n"
        "Текстовые сообщения не принимаются."
    )


# ========== ОТМЕНА ==========

@router.callback_query(F.data == "order_cancel", OrderStates.confirm)
async def cancel_order(callback: CallbackQuery, state: FSMContext, user):
    await state.clear()
    await callback.message.answer(
        "❌ Оформление заказа отменено.",
        reply_markup=get_menu(user)
    )
    await callback.answer()


# ========== МОИ ЗАКАЗЫ ==========

@router.message(F.text == "📦 Мои заказы")
async def my_orders(message: Message, session: AsyncSession):
    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        await message.answer("⛔ У вас нет зарегистрированного магазина.")
        return

    orders = await get_shop_orders(session, shop.id, limit=10)
    if not orders:
        await message.answer("📦 У вас пока нет заказов.")
        return

    text = "📦 <b>Ваши последние заказы:</b>\n\n"
    for order in orders:
        status = ORDER_STATUS_TEXT.get(order.status.value, order.status.value)
        text += (
            f"<b>#{order.id}</b> от {order.created_at.strftime('%d.%m.%Y')}\n"
            f"💰 {order.total_amount:.0f}₽ — {status}\n"
            f"📅 {order.delivery_date}, {order.delivery_time}\n\n"
        )
    await message.answer(text)


# ========== УВЕДОМИТЬ АДМИНОВ (Р/С) ==========

async def _notify_admins_invoice(message, session, order, shop):
    admins = await get_all_admins(session)
    items_text = "\n".join([
        f"• {i.product_name} — {i.weight} кг × {i.price}₽ = {i.subtotal:.0f}₽"
        for i in order.items
    ])
    due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"

    admin_text = (
        f"🔔 <b>Новый заказ #{order.id}!</b>\n\n"
        f"🏪 {shop.shop_name}\n"
        f"👤 {shop.contact_name}\n"
        f"📞 {shop.phone}\n"
        f"📍 {order.delivery_address}\n\n"
        f"Состав:\n{items_text}\n\n"
        f"💰 Итого: <b>{order.total_amount:.0f}₽</b>\n"
        f"🏦 Расчётный счёт — оплата до {due_date}\n"
        f"📅 Доставка: {order.delivery_date}, {order.delivery_time}\n"
    )
    if order.comment:
        admin_text += f"💬 {order.comment}\n"

    for admin in admins:
        try:
            await message.bot.send_message(
                admin.telegram_id,
                admin_text,
                reply_markup=order_management_kb(order.id)
            )
        except Exception as e:
            logger.error(f"❌ Ошибка отправки админу {admin.telegram_id}: {e}")