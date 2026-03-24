from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import get_user, get_shop_by_user, create_shop, get_all_admins
from db.models import UserRole, ShopStatus
from keyboards.client_kb import main_menu_kb, skip_kb, main_menu_with_admin_kb
from keyboards.admin_kb import admin_main_menu_kb, shop_approval_kb
from states.registration import RegistrationStates

router = Router()


def get_client_menu(user):
    """Возвращает нужную клавиатуру в зависимости от роли"""
    if user.role in [UserRole.admin, UserRole.super_admin]:
        return main_menu_with_admin_kb()
    return main_menu_kb()


@router.message(CommandStart())
async def cmd_start(message: Message, session: AsyncSession, state: FSMContext, user):
    await state.clear()

    # Если админ — показываем админку
    if user.role in [UserRole.super_admin, UserRole.admin]:
        await message.answer(
            f"👋 Привет, {message.from_user.first_name}!\n"
            f"🔧 Ты в режиме администратора.",
            reply_markup=admin_main_menu_kb()
        )
        return

    # Проверяем есть ли магазин
    shop = await get_shop_by_user(session, message.from_user.id)

    if shop:
        if shop.status == ShopStatus.approved:
            await message.answer(
                f"👋 Привет, {shop.contact_name}!\n"
                f"🏪 Магазин: {shop.shop_name}\n\n"
                f"Выберите действие:",
                reply_markup=main_menu_kb()
            )
        elif shop.status == ShopStatus.pending:
            await message.answer(
                "⏳ Ваша заявка на регистрацию ещё на рассмотрении.\n"
                "Мы уведомим вас, как только она будет одобрена!"
            )
        elif shop.status == ShopStatus.rejected:
            await message.answer(
                f"❌ Ваша заявка была отклонена.\n"
                f"Причина: {shop.reject_reason or 'не указана'}\n\n"
                f"Для повторной подачи заявки напишите нам."
            )
        elif shop.status == ShopStatus.blocked:
            await message.answer(
                "🚫 Ваш аккаунт заблокирован. Обратитесь к администратору."
            )
    else:
        await message.answer(
            "👋 Добро пожаловать!\n\n"
            "Это бот для оптовых заказов вяленого мяса и закусок.\n\n"
            "Для начала работы нужно зарегистрировать вашу точку.\n"
            "Это займёт 1 минуту 🙂\n\n"
            "📝 Введите название вашего магазина / точки:"
        )
        await state.set_state(RegistrationStates.shop_name)


# ===== ПЕРЕКЛЮЧЕНИЕ РЕЖИМОВ =====

@router.message(F.text == "🔧 Перейти в админ-панель")
async def switch_to_admin(message: Message, user, state: FSMContext):
    await state.clear()
    if user.role not in [UserRole.admin, UserRole.super_admin]:
        return
    await message.answer(
        "🔧 Админ-панель",
        reply_markup=admin_main_menu_kb()
    )


@router.message(F.text == "🏪 Режим магазина")
async def switch_to_shop(message: Message, session: AsyncSession, user, state: FSMContext):
    await state.clear()
    if user.role not in [UserRole.admin, UserRole.super_admin]:
        return

    shop = await get_shop_by_user(session, message.from_user.id)
    if shop and shop.status == ShopStatus.approved:
        await message.answer(
            f"🏪 Режим магазина\n"
            f"Магазин: {shop.shop_name}",
            reply_markup=main_menu_with_admin_kb()
        )
    else:
        await message.answer(
            "🏪 Режим просмотра магазина\n"
            "У вас нет привязанного магазина, но вы можете просматривать каталог.",
            reply_markup=main_menu_with_admin_kb()
        )


# ===== РЕГИСТРАЦИЯ =====

@router.message(RegistrationStates.shop_name)
async def reg_shop_name(message: Message, state: FSMContext):
    await state.update_data(shop_name=message.text)
    await message.answer("👤 Введите ваше ФИО (контактное лицо):")
    await state.set_state(RegistrationStates.contact_name)


@router.message(RegistrationStates.contact_name)
async def reg_contact_name(message: Message, state: FSMContext):
    await state.update_data(contact_name=message.text)
    await message.answer("📞 Введите ваш номер телефона:")
    await state.set_state(RegistrationStates.phone)


@router.message(RegistrationStates.phone)
async def reg_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text)
    await message.answer("📍 Введите адрес вашей точки (для доставки):")
    await state.set_state(RegistrationStates.address)


@router.message(RegistrationStates.address)
async def reg_address(message: Message, state: FSMContext):
    await state.update_data(address=message.text)
    await message.answer(
        "🏦 Введите ИНН вашей организации (для счёта на р/с).\n"
        "Если не нужен — нажмите Пропустить:",
        reply_markup=skip_kb()
    )
    await state.set_state(RegistrationStates.inn)


@router.message(RegistrationStates.inn)
async def reg_inn(message: Message, state: FSMContext, session: AsyncSession):
    inn = message.text if message.text != "Пропустить ➡️" else None
    await _finish_registration(message, state, session, inn)


@router.callback_query(F.data == "skip", RegistrationStates.inn)
async def reg_skip_inn(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    await callback.answer()
    await _finish_registration(callback.message, state, session, inn=None)


async def _finish_registration(message: Message, state: FSMContext,
                                session: AsyncSession, inn: str = None):
    data = await state.get_data()
    await state.clear()

    shop = await create_shop(
        session=session,
        telegram_id=message.chat.id,
        shop_name=data['shop_name'],
        contact_name=data['contact_name'],
        phone=data['phone'],
        address=data['address'],
        inn=inn
    )

    await message.answer(
        "✅ Заявка отправлена!\n\n"
        f"🏪 Магазин: {shop.shop_name}\n"
        f"👤 Контакт: {shop.contact_name}\n"
        f"📞 Телефон: {shop.phone}\n"
        f"📍 Адрес: {shop.address}\n\n"
        "⏳ Ожидайте по��тверждения от администратора.\n"
        "Мы уведомим вас в этом чате!"
    )

    # Уведомляем всех админов
    admins = await get_all_admins(session)
    for admin in admins:
        try:
            await message.bot.send_message(
                admin.telegram_id,
                f"🔔 Новая заявка на регистрацию!\n\n"
                f"🏪 Магазин: {shop.shop_name}\n"
                f"👤 Контакт: {shop.contact_name}\n"
                f"📞 Телефон: {shop.phone}\n"
                f"📍 Адрес: {shop.address}\n"
                f"🏦 ИНН: {shop.inn or 'не указан'}",
                reply_markup=shop_approval_kb(shop.id)
            )
        except Exception:
            pass