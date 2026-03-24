import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_all_settings, set_setting, get_all_admins,
    get_user, set_user_role, get_or_create_user
)
from db.models import UserRole
from filters.role_filter import IsAdmin
from keyboards.admin_kb import admin_main_menu_kb, settings_kb
from states.admin_states import SettingsStates

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


SETTINGS_NAMES = {
    "card_number": "💳 Номер карты",
    "card_holder": "👤 Владелец карты",
    "card_bank": "🏦 Название банка",
    "min_order_amount": "💰 Мин. сумма заказа (₽)",
    "prepayment_percent": "📊 Процент предоплаты (%)",
    "payment_delay_days": "📅 Дней отсрочки",
    "low_stock_threshold": "⚠️ Порог остатка (кг)",
    "company_name": "🏢 Название компании",
    "company_phone": "📞 Телефон компании",
    "company_address": "📍 Адрес компании",
}


# ===== НАСТРОЙКИ =====

@router.message(F.text == "⚙️ Настройки")
async def admin_settings(message: Message, session: AsyncSession):
    settings = await get_all_settings(session)

    text = "⚙️ <b>Настройки бота</b>\n\n"
    for key, name in SETTINGS_NAMES.items():
        value = settings.get(key, "не задано")
        text += f"{name}:\n<code>{value}</code>\n\n"

    await message.answer(text, reply_markup=settings_kb())


@router.callback_query(F.data.startswith("setting_"))
async def select_setting(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    key = callback.data.replace("setting_", "")
    name = SETTINGS_NAMES.get(key, key)

    from db.crud import get_setting
    current = await get_setting(session, key)

    await state.update_data(setting_key=key)
    await state.set_state(SettingsStates.enter_value)

    await callback.message.answer(
        f"⚙️ <b>{name}</b>\n\n"
        f"Текущее значение: <code>{current or 'не задано'}</code>\n\n"
        f"Введите новое значение:"
    )
    await callback.answer()


@router.message(SettingsStates.enter_value)
async def save_setting(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    key = data['setting_key']
    name = SETTINGS_NAMES.get(key, key)
    await state.clear()

    await set_setting(session, key, message.text.strip())

    await message.answer(
        f"✅ <b>{name}</b> обновлено!\n\n"
        f"Новое значение: <code>{message.text.strip()}</code>"
    )


# ===== ИНИЦИАЛИЗАЦИЯ НАСТРОЕК ПО УМОЛЧАНИЮ =====

async def init_default_settings(session: AsyncSession):
    """Вызывается при старте бота"""
    defaults = {
        "card_number": "1234 5678 9012 3456",
        "card_holder": "Иванов И.И.",
        "card_bank": "Сбербанк",
        "min_order_amount": "3000",
        "prepayment_percent": "30",
        "payment_delay_days": "7",
        "low_stock_threshold": "5",
        "company_name": "Вяленое мясо",
        "company_phone": "+7 (999) 123-45-67",
        "company_address": "г. Москва, ул. Примерная, 1",
    }
    for key, value in defaults.items():
        from db.crud import get_setting
        existing = await get_setting(session, key)
        if not existing:
            await set_setting(session, key, value)


# ===== УПРАВЛЕНИЕ АДМИНАМИ =====

@router.message(F.text == "👤 Админы")
async def admin_admins(message: Message, session: AsyncSession, user):
    if user.role != UserRole.super_admin:
        await message.answer("⛔ Только супер-админ может управлять администраторами.")
        return

    admins = await get_all_admins(session)

    text = "👤 <b>Администраторы:</b>\n\n"
    for admin in admins:
        role_text = "👑 Супер-админ" if admin.role == UserRole.super_admin else "🔧 Админ"
        username = f"@{admin.username}" if admin.username else "без username"
        name = admin.full_name or "—"
        text += (
            f"{role_text}\n"
            f"👤 {name} ({username})\n"
            f"🆔 <code>{admin.telegram_id}</code>\n\n"
        )

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Добавить админа", callback_data="add_admin")

    # Кнопки удаления для обычных админов
    for admin in admins:
        if admin.role == UserRole.admin:
            name = admin.full_name or str(admin.telegram_id)
            builder.button(
                text=f"❌ Удалить {name}",
                callback_data=f"remove_admin_{admin.telegram_id}"
            )
    builder.adjust(1)

    await message.answer(text, reply_markup=builder.as_markup())


@router.callback_query(F.data == "add_admin")
async def add_admin_start(callback: CallbackQuery, state: FSMContext, user):
    if user.role != UserRole.super_admin:
        await callback.answer("⛔ Только супер-админ!", show_alert=True)
        return

    await state.set_state(SettingsStates.select_setting)
    await callback.message.answer(
        "➕ <b>Добавление админа</b>\n\n"
        "Введите Telegram ID нового администратора:\n\n"
        "Чтобы узнать свой ID — напишите @userinfobot"
    )
    await callback.answer()


@router.message(SettingsStates.select_setting)
async def process_add_admin(message: Message, state: FSMContext, session: AsyncSession, user):
    if user.role != UserRole.super_admin:
        await state.clear()
        return

    try:
        new_admin_id = int(message.text.strip())
    except ValueError:
        await message.answer("❌ Введите числовой Telegram ID. Например: 123456789")
        return

    await state.clear()

    new_user = await get_or_create_user(session, new_admin_id)
    if new_user.role == UserRole.super_admin:
        await message.answer("⚠️ Этот пользователь уже является супер-админом!")
        return

    await set_user_role(session, new_admin_id, UserRole.admin)

    try:
        await message.bot.send_message(
            new_admin_id,
            "🔧 <b>Вам выданы права администратора!</b>\n\n"
            "Напишите /start чтобы открыть панель управления."
        )
    except Exception as e:
        logger.error(f"Ошибка уведомления нового админа: {e}")

    await message.answer(
        f"✅ Пользователь <code>{new_admin_id}</code> назначен администратором!"
    )


@router.callback_query(F.data.startswith("remove_admin_"))
async def remove_admin(callback: CallbackQuery, session: AsyncSession, user):
    if user.role != UserRole.super_admin:
        await callback.answer("⛔ Только супер-админ!", show_alert=True)
        return

    admin_tg_id = int(callback.data.split("_")[2])
    await set_user_role(session, admin_tg_id, UserRole.client)

    try:
        await callback.bot.send_message(
            admin_tg_id,
            "ℹ️ Ваши права администратора были отозваны."
        )
    except Exception:
        pass

    await callback.answer("✅ Права отозваны!", show_alert=True)
    await callback.message.edit_text(
        f"✅ Пользователь <code>{admin_tg_id}</code> разжалован до клиента."
    )