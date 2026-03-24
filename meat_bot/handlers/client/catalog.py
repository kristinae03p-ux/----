from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InputMediaPhoto
from aiogram.fsm.context import FSMContext
from aiogram.utils.keyboard import InlineKeyboardBuilder
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_categories, get_products_by_category,
    get_product, add_to_cart, get_shop_by_user, get_category
)
from db.models import ShopStatus, UserRole
from keyboards.client_kb import (
    categories_kb, products_kb, weight_kb,
    main_menu_kb, main_menu_with_admin_kb
)
from states.order import CartStates

router = Router()


def get_menu(user):
    if user.role in [UserRole.admin, UserRole.super_admin]:
        return main_menu_with_admin_kb()
    return main_menu_kb()


async def check_access(session: AsyncSession, telegram_id: int, user) -> bool:
    if user.role in [UserRole.admin, UserRole.super_admin]:
        return True
    shop = await get_shop_by_user(session, telegram_id)
    return shop is not None and shop.status == ShopStatus.approved


@router.message(F.text == "📋 Каталог")
async def show_catalog(message: Message, session: AsyncSession, user):
    if not await check_access(session, message.from_user.id, user):
        await message.answer("⛔ Каталог доступен только после подтверждения заявки.")
        return

    categories = await get_categories(session)
    if not categories:
        await message.answer("😔 Категории пока не добавлены.")
        return

    await message.answer(
        "📋 Выберите категорию:",
        reply_markup=categories_kb(categories)
    )


@router.callback_query(F.data == "catalog")
async def show_catalog_cb(callback: CallbackQuery, session: AsyncSession, user):
    if not await check_access(session, callback.from_user.id, user):
        await callback.answer("⛔ Доступ закрыт", show_alert=True)
        return

    categories = await get_categories(session)
    if not categories:
        await callback.message.edit_text("😔 Категории пока не добавлены.")
        return

    try:
        await callback.message.edit_text(
            "📋 Выберите категорию:",
            reply_markup=categories_kb(categories)
        )
    except Exception:
        await callback.message.answer(
            "📋 Выберите категорию:",
            reply_markup=categories_kb(categories)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("cat_") & ~F.data.startswith("cat_back_"))
async def show_products(callback: CallbackQuery, session: AsyncSession, user):
    category_id = int(callback.data.split("_")[1])

    if not await check_access(session, callback.from_user.id, user):
        await callback.answer("⛔ Доступ закрыт", show_alert=True)
        return

    products = await get_products_by_category(session, category_id)
    category = await get_category(session, category_id)
    cat_name = f"{category.emoji} {category.name}" if category else "Категория"

    if not products:
        builder = InlineKeyboardBuilder()
        builder.button(text="◀️ Назад к категориям", callback_data="catalog")
        try:
            await callback.message.edit_text(
                f"{cat_name}\n\n😔 В этой категории пока нет товаров.",
                reply_markup=builder.as_markup()
            )
        except Exception:
            await callback.message.answer(
                f"{cat_name}\n\n😔 В этой категории пока нет товаров.",
                reply_markup=builder.as_markup()
            )
        return

    try:
        await callback.message.edit_text(
            f"{cat_name}\n\nВыберите товар:",
            reply_markup=products_kb(products, category_id)
        )
    except Exception:
        await callback.message.answer(
            f"{cat_name}\n\nВыберите товар:",
            reply_markup=products_kb(products, category_id)
        )
    await callback.answer()


@router.callback_query(F.data.startswith("product_"))
async def show_product(callback: CallbackQuery, session: AsyncSession, user):
    product_id = int(callback.data.split("_")[1])
    product = await get_product(session, product_id)

    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    unit = getattr(product, 'unit', 'kg')
    unit_label = getattr(product, 'unit_label', 'кг')

    if product.stock > 0:
        stock_text = f"📦 В наличии: {product.stock} {unit_label}"
    else:
        stock_text = f"📦 Нет в наличии (можно заказать под заказ 📝)"

    if unit == "kg":
        min_text = f"📏 Мин. заказ: {product.min_weight} {unit_label}"
    else:
        min_text = f"📏 Мин. заказ: {int(product.min_weight)} {unit_label}"

    text = (
        f"🏷 <b>{product.name}</b>\n\n"
        f"📝 {product.description or 'Описание отсутствует'}\n\n"
        f"💰 Цена: <b>{product.price} ₽/{unit_label}</b>\n"
        f"{stock_text}\n"
        f"{min_text}"
    )

    kb = weight_kb(product_id, product.min_weight, max(product.stock, 100), unit)

    # Собираем все фото
    photos = []
    if product.photo_file_id:
        photos.append(product.photo_file_id)
    extra = getattr(product, 'extra_photos', None)
    if extra:
        photos.extend([p.strip() for p in extra.split(",") if p.strip()])

    try:
        await callback.message.delete()
    except Exception:
        pass

    if len(photos) > 1:
        # Несколько фото — отправляем галерею
        media = []
        for i, photo_id in enumerate(photos):
            if i == 0:
                media.append(InputMediaPhoto(media=photo_id, caption=text))
            else:
                media.append(InputMediaPhoto(media=photo_id))
        await callback.message.answer_media_group(media)
        await callback.message.answer("Выберите количество:", reply_markup=kb)
    elif len(photos) == 1:
        await callback.message.answer_photo(
            photo=photos[0],
            caption=text,
            reply_markup=kb
        )
    else:
        await callback.message.answer(text, reply_markup=kb)

    await callback.answer()


@router.callback_query(F.data.startswith("cat_back_"))
async def back_to_category(callback: CallbackQuery, session: AsyncSession, user):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)
    if product:
        products = await get_products_by_category(session, product.category_id)
        category = await get_category(session, product.category_id)
        cat_name = f"{category.emoji} {category.name}" if category else "Категория"
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            f"{cat_name}\n\nВыберите товар:",
            reply_markup=products_kb(products, product.category_id)
        )
    await callback.answer()


@router.callback_query(
    F.data.startswith("weight_") &
    ~F.data.startswith("weight_manual_")
)
async def add_weight_to_cart(callback: CallbackQuery, session: AsyncSession, user):
    parts = callback.data.split("_")
    product_id = int(parts[1])
    weight = float(parts[2])

    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    unit_label = getattr(product, 'unit_label', 'кг')

    if weight < product.min_weight:
        await callback.answer(
            f"⚠️ Минимальный заказ: {product.min_weight} {unit_label}",
            show_alert=True
        )
        return

    # Хватает на складе
    if weight <= product.stock:
        await add_to_cart(session, callback.from_user.id, product_id, weight)
        await callback.answer(
            f"✅ {product.name} {weight} {unit_label} — добавлен в корзину!",
            show_alert=True
        )
        return

    # Не хватает — предлагаем варианты
    builder = InlineKeyboardBuilder()

    if product.stock > 0:
        builder.button(
            text=f"✅ Взять {product.stock} {unit_label} (в наличии)",
            callback_data=f"take_available_{product_id}_{product.stock}"
        )

    builder.button(
        text=f"📝 Заказать {weight} {unit_label} (под заказ)",
        callback_data=f"preorder_{product_id}_{weight}"
    )
    builder.button(
        text="❌ Отмена",
        callback_data=f"product_{product_id}"
    )
    builder.adjust(1)

    await callback.message.answer(
        f"⚠️ <b>{product.name}</b>\n\n"
        f"На складе: <b>{product.stock} {unit_label}</b>\n"
        f"Вы хотите: <b>{weight} {unit_label}</b>\n"
        f"Не хватает: <b>{round(weight - product.stock, 2)} {unit_label}</b>\n\n"
        f"Выберите вариант:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("take_available_"))
async def take_available(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    product_id = int(parts[2])
    weight = float(parts[3])

    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    await add_to_cart(session, callback.from_user.id, product_id, weight)
    unit_label = getattr(product, 'unit_label', 'кг')
    await callback.answer(
        f"✅ {product.name} {weight} {unit_label} — добавлен!",
        show_alert=True
    )
    try:
        await callback.message.delete()
    except Exception:
        pass


@router.callback_query(F.data.startswith("preorder_"))
async def preorder_item(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    product_id = int(parts[1])
    weight = float(parts[2])

    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    await add_to_cart(session, callback.from_user.id, product_id, weight)
    unit_label = getattr(product, 'unit_label', 'кг')

    preorder_note = ""
    if weight > product.stock:
        preorder_note = "\n⚠️ Часть товара будет доставлена после поступления на склад"

    await callback.answer(
        f"📝 {product.name} {weight} {unit_label} — добавлен!{preorder_note}",
        show_alert=True
    )
    try:
        await callback.message.delete()
    except Exception:
        pass


@router.callback_query(F.data.startswith("weight_manual_"))
async def enter_manual_weight(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split("_")[2])
    await state.update_data(product_id=product_id)
    await state.set_state(CartStates.entering_weight)
    await callback.message.answer(
        "✏️ Введите количество:\nНапример: 3.5"
    )
    await callback.answer()


@router.message(CartStates.entering_weight)
async def process_manual_weight(message: Message, state: FSMContext, session: AsyncSession, user):
    try:
        weight = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 3.5")
        return

    data = await state.get_data()

    # Если это редактирование корзины — пропускаем
    if "edit_item_id" in data:
        return

    product_id = data.get('product_id')
    if not product_id:
        await state.clear()
        return

    product = await get_product(session, product_id)
    if not product:
        await message.answer("❌ Товар не найден")
        await state.clear()
        return

    unit_label = getattr(product, 'unit_label', 'кг')

    if weight < product.min_weight:
        await message.answer(
            f"⚠️ Минимальный заказ: {product.min_weight} {unit_label}"
        )
        return

    # Хватает
    if weight <= product.stock:
        await add_to_cart(session, message.from_user.id, product_id, weight)
        await state.clear()
        await message.answer(
            f"✅ {product.name} {weight} {unit_label} — добавлен в корзину!",
            reply_markup=get_menu(user)
        )
        return

    # Не хватает — варианты
    await state.clear()
    builder = InlineKeyboardBuilder()

    if product.stock > 0:
        builder.button(
            text=f"✅ Взять {product.stock} {unit_label} (в наличии)",
            callback_data=f"take_available_{product_id}_{product.stock}"
        )

    builder.button(
        text=f"📝 Заказать {weight} {unit_label} (под заказ)",
        callback_data=f"preorder_{product_id}_{weight}"
    )
    builder.button(
        text="❌ Отмена",
        callback_data=f"product_{product_id}"
    )
    builder.adjust(1)

    await message.answer(
        f"⚠️ <b>{product.name}</b>\n\n"
        f"На складе: <b>{product.stock} {unit_label}</b>\n"
        f"Вы хотите: <b>{weight} {unit_label}</b>\n"
        f"Не хватает: <b>{round(weight - product.stock, 2)} {unit_label}</b>\n\n"
        f"Выберите вариант:",
        reply_markup=builder.as_markup()
    )