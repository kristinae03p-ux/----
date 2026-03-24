import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from db.crud import get_shop_by_user, get_shop_orders, get_setting
from db.models import UserRole, PaymentMethod, OrderStatus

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


@router.message(F.text == "💰 Мои оплаты")
async def my_payments(message: Message, session: AsyncSession):
    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        await message.answer("⛔ У вас нет зарегистрированного магазина.")
        return

    orders = await get_shop_orders(session, shop.id, limit=20)
    if not orders:
        await message.answer("💰 У вас пока нет оплат.")
        return

    now = datetime.now()
    total_debt = 0.0
    text = "💰 <b>Ваши оплаты:</b>\n\n"

    paid_orders = [o for o in orders if o.status == OrderStatus.paid_full]
    unpaid_orders = [
        o for o in orders
        if o.status in [OrderStatus.accepted, OrderStatus.overdue]
        and o.payment_method == PaymentMethod.invoice
    ]
    prepay_orders = [
        o for o in orders
        if o.status == OrderStatus.waiting_prepayment
    ]

    if prepay_orders:
        text += "⏳ <b>Ожидают оплаты:</b>\n"
        for order in prepay_orders:
            method = {
                PaymentMethod.cash: f"💵 Наличные (предоплата {order.prepayment_amount:.0f}₽)",
                PaymentMethod.card: f"💳 Перевод на карту ({order.total_amount:.0f}₽)",
            }.get(order.payment_method, "—")
            text += (
                f"  #{order.id} от {order.created_at.strftime('%d.%m')}\n"
                f"  💰 {order.total_amount:.0f}₽\n"
                f"  {method}\n\n"
            )

    if unpaid_orders:
        text += "⚠️ <b>Задолженности (р/с):</b>\n"
        for order in unpaid_orders:
            if order.payment_due_date:
                diff = (order.payment_due_date - now).days
                if diff < 0:
                    date_text = f"🔴 Просрочено на {abs(diff)} дн."
                else:
                    date_text = f"⏳ Осталось {diff} дн. (до {order.payment_due_date.strftime('%d.%m.%Y')})"
            else:
                date_text = "—"

            text += (
                f"  #{order.id} от {order.created_at.strftime('%d.%m')}\n"
                f"  💰 {order.total_amount:.0f}₽\n"
                f"  {date_text}\n\n"
            )
            total_debt += order.total_amount

    if paid_orders:
        text += "✅ <b>Оплаченные:</b>\n"
        for order in paid_orders[:5]:
            text += (
                f"  #{order.id} от {order.created_at.strftime('%d.%m')}"
                f" — {order.total_amount:.0f}₽ ✅\n"
            )
        text += "\n"

    if total_debt > 0:
        text += f"──────────────────\n💸 Общая задолженность: <b>{total_debt:.0f}₽</b>"

    await message.answer(text)


@router.message(F.text == "📄 Прайс-лист")
async def price_list(message: Message, session: AsyncSession):
    from db.crud import get_categories, get_products_by_category
    categories = await get_categories(session)

    if not categories:
        await message.answer("😔 Прайс-лист пока пуст.")
        return

    text = "📄 <b>Прайс-лист</b>\n\n"
    for cat in categories:
        products = await get_products_by_category(session, cat.id)
        if not products:
            continue
        text += f"{cat.emoji} <b>{cat.name}</b>\n"
        for p in products:
            stock_text = f"{p.stock} кг" if p.stock > 0 else "нет"
            text += (
                f"  • {p.name}\n"
                f"    💰 {p.price} ₽/кг | 📦 {stock_text}\n"
            )
        text += "\n"

    text += f"📏 Минимальный заказ: <b>{await get_setting(session, 'min_order_amount') or 3000}₽</b>"
    await message.answer(text)


@router.message(F.text == "ℹ️ О нас / Контакты")
async def about_us(message: Message, session: AsyncSession):
    from db.crud import get_all_settings
    settings = await get_all_settings(session)

    text = (
        f"ℹ️ <b>{settings.get('company_name', 'Вяленое мясо')}</b>\n\n"
        f"🥩 Оптовые поставки вяленого мяса и закусок\n\n"
        f"📞 Телефон: {settings.get('company_phone', '—')}\n"
        f"📍 Адрес: {settings.get('company_address', '—')}\n\n"
        f"🕐 Режим работы: Пн-Пт 9:00 - 18:00\n\n"
        f"💰 Минимальный заказ: {settings.get('min_order_amount', '3000')}₽\n"
        f"🚚 Доставка: собственный курьер\n"
        f"📅 Отсрочка платежа (р/с): {settings.get('payment_delay_days', '7')} дней"
    )
    await message.answer(text)


@router.message(F.text == "🔄 Повторить заказ")
async def repeat_order(message: Message, session: AsyncSession):
    from db.crud import get_product, add_to_cart, get_cart, clear_cart
    from keyboards.client_kb import main_menu_kb

    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        await message.answer("⛔ У вас нет зарегистрированного магазина.")
        return

    orders = await get_shop_orders(session, shop.id, limit=5)
    completed = [
        o for o in orders
        if o.status not in [OrderStatus.cancelled, OrderStatus.new]
    ]

    if not completed:
        await message.answer("📦 Нет завершённых заказов для повтора.")
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for order in completed:
        builder.button(
            text=f"#{order.id} от {order.created_at.strftime('%d.%m')} — {order.total_amount:.0f}₽",
            callback_data=f"repeat_order_{order.id}"
        )
    builder.adjust(1)

    await message.answer(
        "🔄 <b>Повторить заказ</b>\n\nВыберите заказ:",
        reply_markup=builder.as_markup()
    )


@router.callback_query(F.data.startswith("repeat_order_"))
async def repeat_order_cb(callback: CallbackQuery, session: AsyncSession):
    from db.crud import get_order, get_product, add_to_cart, clear_cart

    order_id = int(callback.data.split("_")[2])
    order = await get_order(session, order_id)

    if not order:
        await callback.answer("❌ Заказ не найден", show_alert=True)
        return

    # Очищаем корзину
    await clear_cart(session, callback.from_user.id)

    added = []
    skipped = []

    for item in order.items:
        product = await get_product(session, item.product_id)
        if not product or not product.is_active:
            skipped.append(f"❌ {item.product_name} — товар недоступен")
            continue

        if product.stock <= 0:
            skipped.append(f"❌ {item.product_name} — нет в наличии")
            continue

        # Если хотим больше чем есть
        weight = min(item.weight, product.stock)
        await add_to_cart(session, callback.from_user.id, item.product_id, weight)

        if weight < item.weight:
            skipped.append(
                f"⚠️ {item.product_name} — добавлено {weight} кг "
                f"(заказывали {item.weight} кг, доступно {product.stock} кг)"
            )
        else:
            added.append(f"✅ {item.product_name} — {weight} кг")

    text = f"🔄 <b>Заказ #{order_id} добавлен в корзину!</b>\n\n"

    if added:
        text += "Добавлено:\n" + "\n".join(added) + "\n\n"
    if skipped:
        text += "Изменения:\n" + "\n".join(skipped) + "\n\n"

    text += "Перейдите в 🛒 Корзину для оформления."

    await callback.message.edit_text(text)
    await callback.answer()

    # ===== МОЙ ПРОФИЛЬ =====

from states.registration import EditProfileStates
from db.crud import get_shop_by_user
from sqlalchemy import update as sa_update
from db.models import Shop


PROFILE_FIELDS = {
    "shop_name": "🏪 Название магазина",
    "contact_name": "👤 Контактное лицо",
    "phone": "📞 Телефон",
    "address": "📍 Адрес доставки",
    "inn": "🏦 ИНН",
}


def profile_edit_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for field, name in PROFILE_FIELDS.items():
        builder.button(text=f"✏️ {name}", callback_data=f"edit_profile_{field}")
    builder.adjust(1)
    return builder.as_markup()


@router.message(F.text == "👤 Мой профиль")
async def my_profile(message: Message, session: AsyncSession):
    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        await message.answer("⛔ У вас нет зарегистрированного магазина.")
        return

    text = (
        f"👤 <b>Мой профиль</b>\n\n"
        f"🏪 Магазин: <b>{shop.shop_name}</b>\n"
        f"👤 Контакт: <b>{shop.contact_name}</b>\n"
        f"📞 Телефон: <b>{shop.phone}</b>\n"
        f"📍 Адрес: <b>{shop.address}</b>\n"
        f"🏦 ИНН: <b>{shop.inn or 'не указан'}</b>\n\n"
        f"Нажмите на поле чтобы изменить:"
    )
    await message.answer(text, reply_markup=profile_edit_kb())


@router.callback_query(F.data.startswith("edit_profile_"))
async def edit_profile_field(callback: CallbackQuery, state: FSMContext):
    field = callback.data.replace("edit_profile_", "")
    field_name = PROFILE_FIELDS.get(field, field)

    await state.update_data(profile_field=field)
    await state.set_state(EditProfileStates.enter_value)

    await callback.message.answer(
        f"✏️ <b>{field_name}</b>\n\nВведите новое значение:"
    )
    await callback.answer()


@router.message(EditProfileStates.enter_value)
async def save_profile_field(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    field = data["profile_field"]
    await state.clear()

    shop = await get_shop_by_user(session, message.from_user.id)
    if not shop:
        await message.answer("❌ Ошибка")
        return

    await session.execute(
        sa_update(Shop).where(Shop.id == shop.id).values(**{field: message.text.strip()})
    )
    await session.commit()

    field_name = PROFILE_FIELDS.get(field, field)
    await message.answer(
        f"✅ <b>{field_name}</b> обновлено!\n"
        f"Новое значение: <b>{message.text.strip()}</b>\n\n"
        f"Изменить что-то ещё?",
        reply_markup=profile_edit_kb()
    )