import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_all_shops, get_shop_by_id, approve_shop,
    reject_shop, get_shop_orders, set_user_role
)
from db.models import ShopStatus, UserRole
from filters.role_filter import IsAdmin
from states.admin_states import RejectShopStates

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


def clients_main_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="⏳ Заявки на рассмотрении", callback_data="clients_pending")
    builder.button(text="✅ Активные магазины", callback_data="clients_approved")
    builder.button(text="❌ Отклонённые", callback_data="clients_rejected")
    builder.button(text="🚫 Заблокированные", callback_data="clients_blocked")
    builder.adjust(1)
    return builder.as_markup()


def shop_detail_kb(shop_id: int, status: ShopStatus):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if status == ShopStatus.pending:
        builder.button(text="✅ Одобрить", callback_data=f"approve_shop_{shop_id}")
        builder.button(text="❌ Отклонить", callback_data=f"reject_shop_{shop_id}")
    elif status == ShopStatus.approved:
        builder.button(text="🚫 Заблокировать", callback_data=f"block_shop_{shop_id}")
        builder.button(text="📦 История заказов", callback_data=f"shop_orders_{shop_id}")
    elif status == ShopStatus.blocked:
        builder.button(text="✅ Разблокировать", callback_data=f"unblock_shop_{shop_id}")
        builder.button(text="📦 История заказов", callback_data=f"shop_orders_{shop_id}")
    elif status == ShopStatus.rejected:
        builder.button(text="✅ Одобрить", callback_data=f"approve_shop_{shop_id}")

    # Кнопка редактирования для всех
    builder.button(text="✏️ Редактировать данные", callback_data=f"edit_shop_data_{shop_id}")
    builder.button(text="◀️ Назад", callback_data="clients_back")
    builder.adjust(2)
    return builder.as_markup()


def format_shop(shop) -> str:
    status_text = {
        ShopStatus.pending: "⏳ На рассмотрении",
        ShopStatus.approved: "✅ Активен",
        ShopStatus.rejected: "❌ Отклонён",
        ShopStatus.blocked: "🚫 Заблокирован",
    }.get(shop.status, "—")

    text = (
        f"🏪 <b>{shop.shop_name}</b>\n\n"
        f"👤 {shop.contact_name}\n"
        f"📞 {shop.phone}\n"
        f"📍 {shop.address}\n"
        f"🏦 ИНН: {shop.inn or 'не указан'}\n"
        f"📊 Статус: {status_text}\n"
    )
    if shop.reject_reason:
        text += f"💬 Причина отклонения: {shop.reject_reason}\n"
    if shop.approved_at:
        text += f"📅 Одобрен: {shop.approved_at.strftime('%d.%m.%Y')}\n"
    return text


@router.message(F.text == "👥 Клиенты")
async def admin_clients(message: Message, session: AsyncSession):
    pending = await get_all_shops(session, status=ShopStatus.pending)
    approved = await get_all_shops(session, status=ShopStatus.approved)
    blocked = await get_all_shops(session, status=ShopStatus.blocked)

    text = (
        f"👥 <b>Клиенты</b>\n\n"
        f"⏳ Заявок на рассмотрении: <b>{len(pending)}</b>\n"
        f"✅ Активных магазинов: <b>{len(approved)}</b>\n"
        f"🚫 Заблокированных: <b>{len(blocked)}</b>\n"
    )
    await message.answer(text, reply_markup=clients_main_kb())


@router.callback_query(F.data == "clients_back")
async def clients_back(callback: CallbackQuery, session: AsyncSession):
    pending = await get_all_shops(session, status=ShopStatus.pending)
    approved = await get_all_shops(session, status=ShopStatus.approved)
    blocked = await get_all_shops(session, status=ShopStatus.blocked)

    text = (
        f"👥 <b>Клиенты</b>\n\n"
        f"⏳ Заявок на рассмотрении: <b>{len(pending)}</b>\n"
        f"✅ Активных магазинов: <b>{len(approved)}</b>\n"
        f"🚫 Заблокированных: <b>{len(blocked)}</b>\n"
    )
    await callback.message.edit_text(text, reply_markup=clients_main_kb())
    await callback.answer()


@router.callback_query(F.data.startswith("clients_"))
async def show_clients_list(callback: CallbackQuery, session: AsyncSession):
    filter_map = {
        "clients_pending": ShopStatus.pending,
        "clients_approved": ShopStatus.approved,
        "clients_rejected": ShopStatus.rejected,
        "clients_blocked": ShopStatus.blocked,
    }
    status = filter_map.get(callback.data)
    shops = await get_all_shops(session, status=status)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    if not shops:
        builder.button(text="◀️ Назад", callback_data="clients_back")
        await callback.message.edit_text(
            "👥 Магазинов не найдено.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    for shop in shops:
        builder.button(
            text=f"🏪 {shop.shop_name} — {shop.contact_name}",
            callback_data=f"client_detail_{shop.id}"
        )
    builder.button(text="◀️ Назад", callback_data="clients_back")
    builder.adjust(1)

    await callback.message.edit_text(
        f"👥 Найдено: <b>{len(shops)}</b>",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("client_detail_"))
async def client_detail(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[2])
    shop = await get_shop_by_id(session, shop_id)

    if not shop:
        await callback.answer("❌ Магазин не найден", show_alert=True)
        return

    text = format_shop(shop)
    await callback.message.edit_text(
        text,
        reply_markup=shop_detail_kb(shop_id, shop.status)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("approve_shop_"))
async def approve_shop_cb(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[2])
    shop = await get_shop_by_id(session, shop_id)

    if not shop:
        await callback.answer("❌ Магазин не найден", show_alert=True)
        return

    await approve_shop(session, shop_id)

    try:
        await callback.bot.send_message(
            shop.user.telegram_id,
            f"✅ <b>Ваша заявка одобрена!</b>\n\n"
            f"🏪 Магазин: {shop.shop_name}\n\n"
            f"Теперь вам доступен полный каталог товаров.\n"
            f"Нажмите /start чтобы начать работу!"
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления клиента: {e}")

    await callback.message.edit_text(
        f"✅ Магазин <b>{shop.shop_name}</b> одобрен!"
    )
    await callback.answer("✅ Одобрено!")


@router.callback_query(F.data.startswith("reject_shop_"))
async def reject_shop_cb(callback: CallbackQuery, state: FSMContext):
    shop_id = int(callback.data.split("_")[2])
    await state.update_data(shop_id=shop_id)
    await state.set_state(RejectShopStates.reason)
    await callback.message.answer("✏️ Введите причину отклонения:")
    await callback.answer()


@router.message(RejectShopStates.reason)
async def reject_shop_reason(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    shop_id = data['shop_id']
    shop = await get_shop_by_id(session, shop_id)
    await state.clear()

    await reject_shop(session, shop_id, message.text)

    try:
        await message.bot.send_message(
            shop.user.telegram_id,
            f"❌ <b>Ваша заявка отклонена.</b>\n\n"
            f"Причина: {message.text}\n\n"
            f"Для повторной подачи обратитесь к администратору."
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления клиента: {e}")

    await message.answer(
        f"❌ Магазин <b>{shop.shop_name}</b> отклонён.\n"
        f"Причина: {message.text}"
    )


@router.callback_query(F.data.startswith("block_shop_"))
async def block_shop_cb(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[2])
    shop = await get_shop_by_id(session, shop_id)

    from sqlalchemy import update
    from db.models import Shop
    await session.execute(
        update(Shop).where(Shop.id == shop_id).values(status=ShopStatus.blocked)
    )
    await session.commit()

    try:
        await callback.bot.send_message(
            shop.user.telegram_id,
            "🚫 <b>Ваш аккаунт заблокирован.</b>\n"
            "Обратитесь к администратору."
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления: {e}")

    await callback.message.edit_text(
        f"🚫 Магазин <b>{shop.shop_name}</b> заблокирован."
    )
    await callback.answer("🚫 Заблокирован!")


@router.callback_query(F.data.startswith("unblock_shop_"))
async def unblock_shop_cb(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[2])
    shop = await get_shop_by_id(session, shop_id)

    from sqlalchemy import update
    from db.models import Shop
    await session.execute(
        update(Shop).where(Shop.id == shop_id).values(status=ShopStatus.approved)
    )
    await session.commit()

    try:
        await callback.bot.send_message(
            shop.user.telegram_id,
            "✅ <b>Ваш аккаунт разблокирован!</b>\n"
            "Нажмите /start чтобы продолжить работу."
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления: {e}")

    await callback.message.edit_text(
        f"✅ Магазин <b>{shop.shop_name}</b> разблокирован."
    )
    await callback.answer("✅ Разблокирован!")


@router.callback_query(F.data.startswith("shop_orders_"))
async def shop_orders_history(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[2])
    shop = await get_shop_by_id(session, shop_id)
    orders = await get_shop_orders(session, shop_id, limit=10)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data=f"client_detail_{shop_id}")

    if not orders:
        await callback.message.edit_text(
            f"📦 Заказов от <b>{shop.shop_name}</b> пока нет.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    STATUS_TEXT = {
        "new": "🆕",
        "waiting_prepayment": "⏳",
        "accepted": "✅",
        "assembling": "📦",
        "delivering": "🚗",
        "delivered": "✅",
        "paid_full": "💰",
        "cancelled": "❌",
        "overdue": "⚠️",
    }

    text = f"📦 <b>Заказы магазина {shop.shop_name}:</b>\n\n"
    total_sum = 0
    for order in orders:
        icon = STATUS_TEXT.get(order.status.value, "•")
        text += (
            f"{icon} Заказ #{order.id} от {order.created_at.strftime('%d.%m.%Y')}\n"
            f"   💰 {order.total_amount:.0f}₽\n"
            f"   📅 {order.delivery_date}\n\n"
        )
        total_sum += order.total_amount

    text += f"──────────────\n💰 Всего: <b>{total_sum:.0f}₽</b>"

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()

    # ===== РЕДАКТИРОВАНИЕ ПРОФИЛЯ КЛИЕНТА АДМИНОМ =====

from states.admin_states import EditProductStates

SHOP_FIELDS = {
    "shop_name": "🏪 Название магазина",
    "contact_name": "👤 Контактное лицо",
    "phone": "📞 Телефон",
    "address": "📍 Адрес",
    "inn": "🏦 ИНН",
}


class EditShopStates(StatesGroup):
    enter_value = State()


def admin_edit_shop_kb(shop_id: int):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for field, name in SHOP_FIELDS.items():
        builder.button(
            text=f"✏️ {name}",
            callback_data=f"admin_edit_shop_{shop_id}_{field}"
        )
    builder.button(text="◀️ Назад", callback_data=f"client_detail_{shop_id}")
    builder.adjust(2)
    return builder.as_markup()


@router.callback_query(F.data.startswith("edit_shop_data_"))
async def admin_edit_shop_menu(callback: CallbackQuery, session: AsyncSession):
    shop_id = int(callback.data.split("_")[3])
    shop = await get_shop_by_id(session, shop_id)
    if not shop:
        await callback.answer("❌ Магазин не найден", show_alert=True)
        return

    await callback.message.edit_text(
        f"✏️ <b>Редактирование: {shop.shop_name}</b>\n\n"
        f"🏪 Название: {shop.shop_name}\n"
        f"👤 Контакт: {shop.contact_name}\n"
        f"📞 Телефон: {shop.phone}\n"
        f"📍 Адрес: {shop.address}\n"
        f"🏦 ИНН: {shop.inn or 'не указан'}\n\n"
        f"Выберите что изменить:",
        reply_markup=admin_edit_shop_kb(shop_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_edit_shop_"))
async def admin_edit_shop_field(callback: CallbackQuery, state: FSMContext):
    parts = callback.data.replace("admin_edit_shop_", "").split("_", 1)
    shop_id = int(parts[0])
    field = parts[1]
    field_name = SHOP_FIELDS.get(field, field)

    await state.update_data(edit_shop_id=shop_id, edit_shop_field=field)
    await state.set_state(EditShopStates.enter_value)

    await callback.message.answer(
        f"✏️ <b>{field_name}</b>\n\nВведите новое значение:"
    )
    await callback.answer()


@router.message(EditShopStates.enter_value)
async def admin_save_shop_field(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    shop_id = data["edit_shop_id"]
    field = data["edit_shop_field"]
    await state.clear()

    from sqlalchemy import update as sa_update
    from db.models import Shop

    await session.execute(
        sa_update(Shop).where(Shop.id == shop_id).values(**{field: message.text.strip()})
    )
    await session.commit()

    field_name = SHOP_FIELDS.get(field, field)
    await message.answer(
        f"✅ <b>{field_name}</b> обновлено!\n"
        f"Новое значение: <b>{message.text.strip()}</b>\n\n"
        f"Изменить что-то ещё?",
        reply_markup=admin_edit_shop_kb(shop_id)
    )