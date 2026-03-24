from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_cart, clear_cart, remove_from_cart,
    update_cart_item, get_shop_by_user, get_setting,
    get_product
)
from db.models import UserRole, ShopStatus
from keyboards.client_kb import cart_kb, main_menu_kb, main_menu_with_admin_kb
from states.order import CartStates

router = Router()


def get_menu(user):
    if user.role in [UserRole.admin, UserRole.super_admin]:
        return main_menu_with_admin_kb()
    return main_menu_kb()


async def format_cart(cart_items: list, min_order: float) -> str:
    if not cart_items:
        return "🛒 Корзина пуста"

    text = "🛒 <b>Ваша корзина:</b>\n\n"
    total = 0
    for i, item in enumerate(cart_items, 1):
        subtotal = item.weight * item.product.price
        total += subtotal
        text += (
            f"{i}. {item.product.name}\n"
            f"   {item.weight} кг × {item.product.price}₽ = {subtotal:.0f}₽\n\n"
        )

    text += "──────────────────\n"
    if total >= min_order:
        text += f"💰 Итого: <b>{total:.0f}₽</b> ✅"
    else:
        diff = min_order - total
        text += (
            f"💰 Итого: <b>{total:.0f}₽</b>\n"
            f"⚠️ Минимальный заказ: {min_order:.0f}₽\n"
            f"Добавьте ещё на <b>{diff:.0f}₽</b>"
        )
    return text


@router.message(F.text == "🛒 Корзина")
async def show_cart(message: Message, session: AsyncSession, user):
    cart = await get_cart(session, message.from_user.id)
    min_order = float(await get_setting(session, "min_order_amount") or 3000)

    if not cart:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="📋 Перейти в каталог", callback_data="catalog")
        await message.answer(
            "🛒 Корзина пуста\n\nДобавьте товары из каталога!",
            reply_markup=builder.as_markup()
        )
        return

    text = await format_cart(cart, min_order)
    total = sum(i.weight * i.product.price for i in cart)

    if total >= min_order:
        await message.answer(text, reply_markup=cart_kb())
    else:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="📋 Вернуться в каталог", callback_data="catalog")
        builder.button(text="❌ Очистить корзину", callback_data="cart_clear")
        builder.adjust(1)
        await message.answer(text, reply_markup=builder.as_markup())


@router.callback_query(F.data == "cart_clear")
async def clear_cart_cb(callback: CallbackQuery, session: AsyncSession):
    await clear_cart(session, callback.from_user.id)
    await callback.message.edit_text("🛒 Корзина очищена.")
    await callback.answer("Корзина очищена!")


@router.callback_query(F.data == "cart_edit")
async def edit_cart(callback: CallbackQuery, session: AsyncSession):
    cart = await get_cart(session, callback.from_user.id)
    if not cart:
        await callback.answer("Корзина пуста!", show_alert=True)
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for item in cart:
        builder.button(
            text=f"✏️ {item.product.name} ({item.weight} кг)",
            callback_data=f"edit_item_{item.id}"
        )
    builder.button(text="◀️ Назад", callback_data="back_to_cart")
    builder.adjust(1)

    await callback.message.edit_text(
        "✏️ Выберите позицию для редактирования:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("edit_item_"))
async def edit_item_menu(callback: CallbackQuery, session: AsyncSession):
    item_id = int(callback.data.split("_")[2])
    cart = await get_cart(session, callback.from_user.id)
    item = next((i for i in cart if i.id == item_id), None)

    if not item:
        await callback.answer("❌ Позиция не найдена", show_alert=True)
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()

    # Кнопки быстрого изменения веса
    all_weights = [0.5, 1, 2, 3, 5, 10, 15, 20]
    available = [w for w in all_weights if w <= item.product.stock]
    for w in available:
        builder.button(
            text=f"{w} кг",
            callback_data=f"setweight_{item_id}_{w}"
        )
    builder.button(
        text="✏️ Ввести вручную",
        callback_data=f"manualweight_{item_id}"
    )
    builder.button(
        text="❌ Удалить позицию",
        callback_data=f"remove_item_{item_id}"
    )
    builder.button(text="◀️ Назад", callback_data="cart_edit")
    builder.adjust(3)

    subtotal = item.weight * item.product.price
    await callback.message.edit_text(
        f"✏️ <b>{item.product.name}</b>\n\n"
        f"Текущее количество: <b>{item.weight} кг</b>\n"
        f"Цена: {item.product.price}₽/кг\n"
        f"Сумма: {subtotal:.0f}₽\n"
        f"Доступно на складе: {item.product.stock} кг\n\n"
        f"Выберите новое количество:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("setweight_"))
async def set_item_weight(callback: CallbackQuery, session: AsyncSession):
    parts = callback.data.split("_")
    item_id = int(parts[1])
    new_weight = float(parts[2])

    cart = await get_cart(session, callback.from_user.id)
    item = next((i for i in cart if i.id == item_id), None)

    if not item:
        await callback.answer("❌ Позиция не найдена", show_alert=True)
        return

    if new_weight > item.product.stock:
        await callback.answer(
            f"⚠️ Доступно только {item.product.stock} кг",
            show_alert=True
        )
        return

    await update_cart_item(session, item_id, new_weight)
    await callback.answer(f"✅ Количество изменено на {new_weight} кг!")

    # Возвращаемся к корзине
    cart = await get_cart(session, callback.from_user.id)
    min_order = float(await get_setting(session, "min_order_amount") or 3000)
    text = await format_cart(cart, min_order)
    total = sum(i.weight * i.product.price for i in cart)

    if total >= min_order:
        await callback.message.edit_text(text, reply_markup=cart_kb())
    else:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="📋 Вернуться в каталог", callback_data="catalog")
        builder.button(text="❌ Очистить корзину", callback_data="cart_clear")
        builder.adjust(1)
        await callback.message.edit_text(text, reply_markup=builder.as_markup())


@router.callback_query(F.data.startswith("manualweight_"))
async def manual_weight_edit(callback: CallbackQuery, state: FSMContext):
    item_id = int(callback.data.split("_")[1])
    await state.update_data(edit_item_id=item_id)
    await state.set_state(CartStates.entering_weight)
    await callback.message.answer(
        "✏️ Введите новое количество в кг:\nНапример: 3.5"
    )
    await callback.answer()


@router.message(CartStates.entering_weight)
async def process_manual_weight_edit(message: Message, state: FSMContext, session: AsyncSession):
    try:
        new_weight = float(message.text.replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число. Например: 3.5")
        return

    data = await state.get_data()

    # Редактирование существующей позиции в корзине
    if "edit_item_id" in data:
        item_id = data["edit_item_id"]
        await state.clear()

        cart = await get_cart(session, message.from_user.id)
        item = next((i for i in cart if i.id == item_id), None)

        if not item:
            await message.answer("❌ Позиция не найдена")
            return

        if new_weight < item.product.min_weight:
            await message.answer(
                f"⚠️ Минимальный заказ: {item.product.min_weight} кг"
            )
            return

        if new_weight > item.product.stock:
            await message.answer(
                f"⚠️ Доступно только {item.product.stock} кг"
            )
            return

        await update_cart_item(session, item_id, new_weight)

        cart = await get_cart(session, message.from_user.id)
        min_order = float(await get_setting(session, "min_order_amount") or 3000)
        text = await format_cart(cart, min_order)
        total = sum(i.weight * i.product.price for i in cart)

        if total >= min_order:
            await message.answer(
                f"✅ Количество обновлено на {new_weight} кг!\n\n" + text,
                reply_markup=cart_kb()
            )
        else:
            from aiogram.utils.keyboard import InlineKeyboardBuilder
            builder = InlineKeyboardBuilder()
            builder.button(text="📋 Вернуться в каталог", callback_data="catalog")
            builder.button(text="❌ Очистить корзину", callback_data="cart_clear")
            builder.adjust(1)
            await message.answer(
                f"✅ Количество обновлено!\n\n" + text,
                reply_markup=builder.as_markup()
            )
        return

    # Добавление нового товара в корзину (из каталога)
    product_id = data.get("product_id")
    if not product_id:
        await state.clear()
        return

    product = await get_product(session, product_id)
    if not product:
        await message.answer("❌ Товар не найден")
        await state.clear()
        return

    if new_weight < product.min_weight:
        await message.answer(
            f"⚠️ Минимальный заказ по этой позиции: {product.min_weight} кг"
        )
        return

    if new_weight > product.stock:
        await message.answer(f"⚠️ Доступно только {product.stock} кг")
        return

    from db.crud import add_to_cart
    await add_to_cart(session, message.from_user.id, product_id, new_weight)
    await state.clear()
    await message.answer(f"✅ {product.name} {new_weight} кг — добавлен в корзину!")


@router.callback_query(F.data.startswith("remove_item_"))
async def remove_item(callback: CallbackQuery, session: AsyncSession):
    item_id = int(callback.data.split("_")[2])
    await remove_from_cart(session, item_id)
    await callback.answer("Товар удалён!")

    cart = await get_cart(session, callback.from_user.id)
    if not cart:
        await callback.message.edit_text("🛒 Корзина пуста.")
        return

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for item in cart:
        builder.button(
            text=f"✏️ {item.product.name} ({item.weight} кг)",
            callback_data=f"edit_item_{item.id}"
        )
    builder.button(text="◀️ Назад", callback_data="back_to_cart")
    builder.adjust(1)
    await callback.message.edit_reply_markup(reply_markup=builder.as_markup())


@router.callback_query(F.data == "back_to_cart")
async def back_to_cart(callback: CallbackQuery, session: AsyncSession):
    cart = await get_cart(session, callback.from_user.id)
    min_order = float(await get_setting(session, "min_order_amount") or 3000)
    text = await format_cart(cart, min_order)
    total = sum(i.weight * i.product.price for i in cart)

    if total >= min_order:
        await callback.message.edit_text(text, reply_markup=cart_kb())
    else:
        from aiogram.utils.keyboard import InlineKeyboardBuilder
        builder = InlineKeyboardBuilder()
        builder.button(text="📋 Вернуться в каталог", callback_data="catalog")
        builder.button(text="❌ Очистить корзину", callback_data="cart_clear")
        builder.adjust(1)
        await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()