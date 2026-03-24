from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, ContentType
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_categories, get_products_by_category, get_product,
    create_product, update_product, create_category,
    update_category, delete_category, get_all_products
)
from keyboards.admin_kb import (
    products_admin_kb, product_actions_kb,
    categories_admin_kb, confirm_delete_kb
)
from filters.role_filter import IsAdmin
from states.admin_states import AddProductStates, AddCategoryStates, EditProductStates

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


@router.message(F.text == "📦 Товары")
async def admin_products(message: Message, session: AsyncSession):
    products = await get_all_products(session)
    if not products:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="➕ Добавить товар", callback_data="admin_add_product")
        builder.button(text="📁 Категории", callback_data="admin_categories")
        builder.adjust(1)
        await message.answer(
            "📦 Товаров пока нет.\n\nДобавьте первый товар:",
            reply_markup=builder.as_markup()
        )
        return

    await message.answer(
        f"📦 Все товары ({len(products)} шт.):",
        reply_markup=products_admin_kb(products)
    )


@router.callback_query(F.data == "admin_products_list")
async def admin_products_list(callback: CallbackQuery, session: AsyncSession):
    products = await get_all_products(session)
    await callback.message.edit_text(
        f"📦 Все товары ({len(products)} шт.):",
        reply_markup=products_admin_kb(products)
    )


@router.callback_query(F.data.startswith("admin_product_"))
async def admin_product_detail(callback: CallbackQuery, session: AsyncSession):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    unit_label = getattr(product, 'unit_label', 'кг')

    text = (
        f"📦 <b>{product.name}</b>\n\n"
        f"📁 Категория: {product.category.name if product.category else '—'}\n"
        f"📝 Описание: {product.description or '—'}\n"
        f"💰 Цена: {product.price} ₽/{unit_label}\n"
        f"📏 Мин. заказ: {product.min_weight} {unit_label}\n"
        f"📦 Остаток: {product.stock} {unit_label}\n"
        f"⚠️ Порог уведомления: {product.low_stock_threshold} {unit_label}\n"
        f"👁 Статус: {'✅ Активен' if product.is_active else '🔴 Скрыт'}"
    )
    await callback.message.edit_text(
        text,
        reply_markup=product_actions_kb(product_id, product.is_active)
    )


# ===== ДОБАВИТЬ ТОВАР =====

@router.callback_query(F.data == "admin_add_product")
async def start_add_product(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    categories = await get_categories(session, only_active=False)
    if not categories:
        await callback.message.answer(
            "❌ Сначала создайте хотя бы одну категорию!\n"
            "Нажмите 📦 Товары → 📁 Категории"
        )
        await callback.answer()
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for cat in categories:
        builder.button(text=f"{cat.emoji} {cat.name}", callback_data=f"newcat_{cat.id}")
    builder.adjust(2)

    await callback.message.answer(
        "➕ Добавление товара\n\nШаг 1/7: Выберите категорию:",
        reply_markup=builder.as_markup()
    )
    await state.set_state(AddProductStates.category)
    await callback.answer()


@router.callback_query(F.data.startswith("newcat_"), AddProductStates.category)
async def add_product_category(callback: CallbackQuery, state: FSMContext):
    category_id = int(callback.data.split("_")[1])
    await state.update_data(category_id=category_id)
    await callback.message.answer("Шаг 2/7: Введите название товара:")
    await state.set_state(AddProductStates.name)
    await callback.answer()


@router.message(AddProductStates.name)
async def add_product_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await message.answer("Шаг 3/7: Введите описание товара:")
    await state.set_state(AddProductStates.description)


@router.message(AddProductStates.description)
async def add_product_description(message: Message, state: FSMContext):
    await state.update_data(description=message.text)
    
    # Сначала выбор единицы измерения
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="⚖️ Килограммы (кг)", callback_data="unit_kg")
    builder.button(text="📦 Штуки (шт)", callback_data="unit_pcs")
    builder.button(text="🛍 Пачки (пачка)", callback_data="unit_pack")
    builder.adjust(1)
    
    await message.answer(
        "Шаг 4/7: Выберите единицу измерения товара:",
        reply_markup=builder.as_markup()
    )
    await state.set_state(AddProductStates.unit)


@router.callback_query(F.data.startswith("unit_"), AddProductStates.unit)
async def add_product_unit(callback: CallbackQuery, state: FSMContext):
    unit_map = {
        "unit_kg": ("kg", "кг"),
        "unit_pcs": ("pcs", "шт"),
        "unit_pack": ("pcs", "пачка"),
    }
    unit, unit_label = unit_map.get(callback.data, ("kg", "кг"))
    await state.update_data(unit=unit, unit_label=unit_label)
    
    unit_label_show = unit_map.get(callback.data, ("kg", "кг"))[1]
    await callback.message.answer(
        f"Шаг 5/7: Отправьте фото товара (или напишите 'пропустить'):"
    )
    await state.set_state(AddProductStates.photo)
    await callback.answer()


@router.message(AddProductStates.photo)
async def add_product_photo(message: Message, state: FSMContext):
    if message.photo:
        photo_file_id = message.photo[-1].file_id
        data = await state.get_data()
        existing_photos = data.get('all_photos', [])
        existing_photos.append(photo_file_id)
        await state.update_data(
            photo_file_id=existing_photos[0],
            all_photos=existing_photos
        )

        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text=f"📸 Добавлено {len(existing_photos)} фото. Ещё?", callback_data="add_more_photo")
        builder.button(text="✅ Готово, дальше", callback_data="photos_done")
        builder.adjust(1)

        await message.answer(
            f"📸 Фото #{len(existing_photos)} добавлено!\n\n"
            f"Отправьте ещё фото или нажмите 'Готово':",
            reply_markup=builder.as_markup()
        )
    else:
        await state.update_data(photo_file_id=None, all_photos=[])
        data = await state.get_data()
        unit_label = data.get('unit_label', 'кг')
        await message.answer(f"Шаг 6/7: Введите цену за 1 {unit_label} (₽):")
        await state.set_state(AddProductStates.price)


@router.callback_query(F.data == "add_more_photo", AddProductStates.photo)
async def add_more_photo(callback: CallbackQuery):
    await callback.message.answer("📸 Отправьте следующее фото:")
    await callback.answer()


@router.callback_query(F.data == "photos_done", AddProductStates.photo)
async def photos_done(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    unit_label = data.get('unit_label', 'кг')
    photos_count = len(data.get('all_photos', []))
    await callback.message.answer(
        f"✅ {photos_count} фото сохранено!\n\n"
        f"Шаг 6/7: Введите цену за 1 {unit_label} (₽):"
    )
    await state.set_state(AddProductStates.price)
    await callback.answer()

@router.message(AddProductStates.price)
async def add_product_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 1200")
        return
    await state.update_data(price=price)
    
    data = await state.get_data()
    unit_label = data.get('unit_label', 'кг')
    unit = data.get('unit', 'kg')
    
    if unit == "kg":
        await message.answer(
            f"Шаг 6.5/7: Введите минимальный заказ ({unit_label}). Например: 0.5"
        )
    else:
        await message.answer(
            f"Шаг 6.5/7: Введите минимальный заказ ({unit_label}). Например: 1"
        )
    await state.set_state(AddProductStates.min_weight)


@router.message(AddProductStates.min_weight)
async def add_product_min_weight(message: Message, state: FSMContext):
    try:
        min_weight = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 0.5")
        return
    await state.update_data(min_weight=min_weight)
    
    data = await state.get_data()
    unit_label = data.get('unit_label', 'кг')
    
    await message.answer(f"Шаг 7/7: Введите остаток на складе ({unit_label}):")
    await state.set_state(AddProductStates.stock)


@router.message(AddProductStates.stock)
async def add_product_stock(message: Message, state: FSMContext, session: AsyncSession):
    try:
        stock = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 50")
        return

    data = await state.get_data()
    await state.clear()

    unit = data.get('unit', 'kg')
    unit_label = data.get('unit_label', 'кг')

    # Доп. фото
    all_photos = data.get('all_photos', [])
    extra_photos = ",".join(all_photos[1:]) if len(all_photos) > 1 else None

    product = await create_product(
        session=session,
        category_id=data['category_id'],
        name=data['name'],
        description=data.get('description'),
        photo_file_id=data.get('photo_file_id'),
        price=data['price'],
        min_weight=data.get('min_weight', 0.5),
        stock=stock,
        unit=unit,
        unit_label=unit_label
    )

    # Сохраняем доп. фото
    if extra_photos:
        await update_product(session, product.id, extra_photos=extra_photos)

    photos_text = f"\n📸 Фото: {len(all_photos)} шт." if all_photos else ""

    await message.answer(
        f"✅ Товар добавлен!\n\n"
        f"🏷 {product.name}\n"
        f"💰 {product.price} ₽/{unit_label}\n"
        f"📦 Остаток: {product.stock} {unit_label}"
        f"{photos_text}"
    )

# ===== РЕДАКТИРОВАТЬ ТОВАР =====

@router.callback_query(F.data.startswith("toggle_product_"))
async def toggle_product(callback: CallbackQuery, session: AsyncSession):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    new_status = not product.is_active
    await update_product(session, product_id, is_active=new_status)
    status_text = "✅ показан" if new_status else "🔴 скрыт"
    await callback.answer(f"Товар {status_text}!", show_alert=True)

    product.is_active = new_status
    await callback.message.edit_reply_markup(
        reply_markup=product_actions_kb(product_id, new_status)
    )


@router.callback_query(F.data.startswith("delete_product_"))
async def delete_product_confirm(callback: CallbackQuery):
    product_id = int(callback.data.split("_")[2])
    await callback.message.edit_reply_markup(
        reply_markup=confirm_delete_kb("product", product_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("confirm_delete_product_"))
async def delete_product_execute(callback: CallbackQuery, session: AsyncSession):
    product_id = int(callback.data.split("_")[3])
    await update_product(session, product_id, is_active=False)
    await callback.message.edit_text("❌ Товар удалён (скрыт из каталога).")
    await callback.answer()


@router.callback_query(F.data == "cancel_delete")
async def cancel_delete(callback: CallbackQuery, session: AsyncSession):
    await callback.answer("Отменено")
    products = await get_all_products(session)
    await callback.message.edit_text(
        f"📦 Все товары ({len(products)} шт.):",
        reply_markup=products_admin_kb(products)
    )


# ===== КАТЕГОРИИ =====

@router.callback_query(F.data == "admin_categories")
async def admin_categories(callback: CallbackQuery, session: AsyncSession):
    categories = await get_categories(session, only_active=False)
    await callback.message.edit_text(
        "📁 Управление категориями:",
        reply_markup=categories_admin_kb(categories)
    )


@router.callback_query(F.data == "admin_add_category")
async def start_add_category(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("➕ Введите название новой категории:")
    await state.set_state(AddCategoryStates.name)
    await callback.answer()


@router.message(AddCategoryStates.name)
async def add_category_name(message: Message, state: FSMContext):
    await state.update_data(name=message.text)
    await message.answer(
        "Введите эмодзи для категории (например 🥩):\n"
        "Или напишите 'пропустить' для стандартного 📦"
    )
    await state.set_state(AddCategoryStates.emoji)


@router.message(AddCategoryStates.emoji)
async def add_category_emoji(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    emoji = message.text if message.text != "пропустить" else "📦"
    await state.clear()
    category = await create_category(session, data['name'], emoji)
    await message.answer(f"✅ Категория создана: {category.emoji} {category.name}")


@router.callback_query(F.data.startswith("admin_cat_"))
async def admin_category_detail(callback: CallbackQuery, session: AsyncSession):
    cat_id = int(callback.data.split("_")[2])
    from db.models import Category
    from sqlalchemy import select
    result = await session.execute(
        select(Category).where(Category.id == cat_id)
    )
    cat = result.scalar_one_or_none()
    if not cat:
        await callback.answer("❌ Категория не найдена", show_alert=True)
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    toggle_text = "🔴 Скрыть" if cat.is_active else "✅ Показать"
    builder.button(text=toggle_text, callback_data=f"toggle_cat_{cat_id}")
    builder.button(text="❌ Удалить", callback_data=f"confirm_delete_category_{cat_id}")
    builder.button(text="◀️ Назад", callback_data="admin_categories")
    builder.adjust(2)

    await callback.message.edit_text(
        f"📁 Категория: {cat.emoji} {cat.name}\n"
        f"Статус: {'✅ Активна' if cat.is_active else '🔴 Скрыта'}",
        reply_markup=builder.as_markup()
    )


@router.callback_query(F.data.startswith("toggle_cat_"))
async def toggle_category(callback: CallbackQuery, session: AsyncSession):
    cat_id = int(callback.data.split("_")[2])
    from db.models import Category
    from sqlalchemy import select
    result = await session.execute(
        select(Category).where(Category.id == cat_id)
    )
    cat = result.scalar_one_or_none()
    if cat:
        await update_category(session, cat_id, is_active=not cat.is_active)
        await callback.answer("Статус изменён!", show_alert=True)


@router.callback_query(F.data.startswith("confirm_delete_category_"))
async def delete_category_execute(callback: CallbackQuery, session: AsyncSession):
    cat_id = int(callback.data.split("_")[3])
    await delete_category(session, cat_id)
    await callback.message.edit_text("❌ Категория удалена.")
    await callback.answer()


# ===== РЕДАКТИРОВАНИЕ ТОВАРА =====

EDIT_FIELDS = {
    "name": "Название",
    "description": "Описание",
    "price": "Цена (₽/ед.)",
    "min_weight": "Мин. заказ",
    "stock": "Остаток",
    "low_stock_threshold": "Порог уведомления",
}


def edit_product_fields_kb(product_id: int):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for field, name in EDIT_FIELDS.items():
        builder.button(
            text=f"✏️ {name}",
            callback_data=f"editfield_{product_id}_{field}"
        )
    builder.button(text="🖼 Изменить фото", callback_data=f"editfield_{product_id}_photo")
    builder.button(text="📁 Изменить категорию", callback_data=f"editfield_{product_id}_category")
    builder.button(text="◀️ Назад", callback_data=f"admin_product_{product_id}")
    builder.adjust(2)
    return builder.as_markup()


@router.callback_query(F.data.startswith("edit_product_"))
async def edit_product_menu(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    await state.clear()
    await callback.message.edit_text(
        f"✏️ <b>Редактирование: {product.name}</b>\n\nВыберите что изменить:",
        reply_markup=edit_product_fields_kb(product_id)
    )
    await callback.answer()


@router.callback_query(F.data.startswith("editfield_"))
async def edit_product_field(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    parts = callback.data.split("_")
    product_id = int(parts[1])
    field = parts[2]

    product = await get_product(session, product_id)
    if not product:
        await callback.answer("❌ Товар не найден", show_alert=True)
        return

    await state.update_data(edit_product_id=product_id, edit_field=field)

    if field == "photo":
        await state.set_state(EditProductStates.enter_photo)
        await callback.message.answer("🖼 Отправьте новое фото товара:")

    elif field == "category":
        categories = await get_categories(session, only_active=False)
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        for cat in categories:
            builder.button(
                text=f"{cat.emoji} {cat.name}",
                callback_data=f"editcat_{product_id}_{cat.id}"
            )
        builder.adjust(2)
        await state.set_state(EditProductStates.enter_category)
        await callback.message.answer(
            "📁 Выберите новую категорию:",
            reply_markup=builder.as_markup()
        )

    else:
        field_name = EDIT_FIELDS.get(field, field)
        current = getattr(product, field, "—")
        await state.set_state(EditProductStates.enter_value)
        await callback.message.answer(
            f"✏️ <b>{field_name}</b>\n\n"
            f"Текущее значение: <code>{current}</code>\n\n"
            f"Введите новое значение:"
        )

    await callback.answer()


@router.message(EditProductStates.enter_value)
async def save_edited_field(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    product_id = data["edit_product_id"]
    field = data["edit_field"]
    await state.clear()

    value = message.text
    float_fields = ["price", "min_weight", "stock", "low_stock_threshold"]
    if field in float_fields:
        try:
            value = float(message.text.replace(",", "."))
        except ValueError:
            await message.answer("❌ Введите число. Например: 1200")
            return

    await update_product(session, product_id, **{field: value})
    field_name = EDIT_FIELDS.get(field, field)

    await message.answer(
        f"✅ <b>{field_name}</b> обновлено!\n"
        f"Новое значение: <code>{value}</code>\n\n"
        f"Хотите изменить что-то ещё?",
        reply_markup=edit_product_fields_kb(product_id)
    )


@router.message(EditProductStates.enter_photo)
async def save_edited_photo(message: Message, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    product_id = data["edit_product_id"]
    await state.clear()

    if not message.photo:
        await message.answer("❌ Отправьте именно фото!")
        await state.set_state(EditProductStates.enter_photo)
        return

    photo_file_id = message.photo[-1].file_id
    await update_product(session, product_id, photo_file_id=photo_file_id)

    await message.answer(
        "✅ Фото товара обновлено!\n\nХотите изменить что-то ещё?",
        reply_markup=edit_product_fields_kb(product_id)
    )


@router.callback_query(EditProductStates.enter_category)
async def edit_product_category(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    if not callback.data.startswith("editcat_"):
        await callback.answer()
        return

    parts = callback.data.split("_")
    product_id = int(parts[1])
    cat_id = int(parts[2])
    await state.clear()

    await update_product(session, product_id, category_id=cat_id)
    product = await get_product(session, product_id)

    await callback.message.edit_text(
        f"✅ Категория товара <b>{product.name}</b> обновлена!\n\nХотите изменить что-то ещё?",
        reply_markup=edit_product_fields_kb(product_id)
    )
    await callback.answer()