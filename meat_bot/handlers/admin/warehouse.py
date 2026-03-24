import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import (
    get_all_products, get_product, update_stock,
    get_low_stock_products, get_stock_movements
)
from db.models import OrderStatus
from filters.role_filter import IsAdmin
from states.admin_states import WarehouseStates

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


def warehouse_main_kb(products):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Приход товара", callback_data="warehouse_income")
    builder.button(text="⚠️ Заканчивающиеся", callback_data="warehouse_low")
    builder.button(text="📋 История движения", callback_data="warehouse_history")
    builder.adjust(1)
    return builder.as_markup()


def products_for_income_kb(products):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for p in products:
        stock_icon = "✅" if p.stock > p.low_stock_threshold else "⚠️" if p.stock > 0 else "❌"
        builder.button(
            text=f"{stock_icon} {p.name} — {p.stock} кг",
            callback_data=f"income_product_{p.id}"
        )
    builder.button(text="◀️ Назад", callback_data="warehouse_back")
    builder.adjust(1)
    return builder.as_markup()


@router.message(F.text == "📊 Склад")
async def admin_warehouse(message: Message, session: AsyncSession):
    products = await get_all_products(session, only_active=False)

    if not products:
        await message.answer(
            "📊 <b>Склад</b>\n\nТоваров пока нет.",
            reply_markup=warehouse_main_kb(products)
        )
        return

    # Группируем по категориям
    categories = {}
    for p in products:
        cat_name = p.category.name if p.category else "Без категории"
        if cat_name not in categories:
            categories[cat_name] = []
        categories[cat_name].append(p)

    text = "📊 <b>Остатки на складе:</b>\n\n"
    for cat_name, prods in categories.items():
        text += f"<b>{cat_name}:</b>\n"
        for p in prods:
            if not p.is_active:
                icon = "🔴"
            elif p.stock <= 0:
                icon = "❌"
            elif p.stock <= p.low_stock_threshold:
                icon = "⚠️"
            else:
                icon = "✅"
            text += f"  {icon} {p.name}: {p.stock} кг\n"
        text += "\n"

    await message.answer(text, reply_markup=warehouse_main_kb(products))


@router.callback_query(F.data == "warehouse_back")
async def warehouse_back(callback: CallbackQuery, session: AsyncSession):
    products = await get_all_products(session, only_active=False)
    categories = {}
    for p in products:
        cat_name = p.category.name if p.category else "Без категории"
        if cat_name not in categories:
            categories[cat_name] = []
        categories[cat_name].append(p)

    text = "📊 <b>Остатки на складе:</b>\n\n"
    for cat_name, prods in categories.items():
        text += f"<b>{cat_name}:</b>\n"
        for p in prods:
            if not p.is_active:
                icon = "🔴"
            elif p.stock <= 0:
                icon = "❌"
            elif p.stock <= p.low_stock_threshold:
                icon = "⚠️"
            else:
                icon = "✅"
            text += f"  {icon} {p.name}: {p.stock} кг\n"
        text += "\n"

    await callback.message.edit_text(text, reply_markup=warehouse_main_kb(products))
    await callback.answer()


@router.callback_query(F.data == "warehouse_income")
async def warehouse_income(callback: CallbackQuery, session: AsyncSession):
    products = await get_all_products(session, only_active=False)
    if not products:
        await callback.answer("❌ Нет товаров", show_alert=True)
        return
    await callback.message.edit_text(
        "➕ <b>Приход товара</b>\n\nВыберите товар:",
        reply_markup=products_for_income_kb(products)
    )
    await callback.answer()


@router.callback_query(F.data == "warehouse_low")
async def warehouse_low(callback: CallbackQuery, session: AsyncSession):
    products = await get_low_stock_products(session)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data="warehouse_back")

    if not products:
        await callback.message.edit_text(
            "✅ Заканчивающихся товаров нет!",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    text = "⚠️ <b>Заканчивающиеся товары:</b>\n\n"
    for p in products:
        icon = "❌" if p.stock <= 0 else "⚠️"
        text += f"{icon} {p.name}: {p.stock} кг (порог: {p.low_stock_threshold} кг)\n"

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data == "warehouse_history")
async def warehouse_history(callback: CallbackQuery, session: AsyncSession):
    products = await get_all_products(session, only_active=False)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    for p in products:
        builder.button(
            text=f"{p.name}",
            callback_data=f"history_product_{p.id}"
        )
    builder.button(text="◀️ Назад", callback_data="warehouse_back")
    builder.adjust(1)

    await callback.message.edit_text(
        "📋 <b>История движения</b>\n\nВыберите товар:",
        reply_markup=builder.as_markup()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("history_product_"))
async def show_product_history(callback: CallbackQuery, session: AsyncSession):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)
    movements = await get_stock_movements(session, product_id, limit=20)

    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="◀️ Назад", callback_data="warehouse_history")

    if not movements:
        await callback.message.edit_text(
            f"📋 История движения: <b>{product.name}</b>\n\nДвижений пока нет.",
            reply_markup=builder.as_markup()
        )
        await callback.answer()
        return

    text = f"📋 <b>История: {product.name}</b>\nТекущий остаток: {product.stock} кг\n\n"
    for m in movements:
        type_icon = {
            "income": "➕",
            "outcome": "➖",
            "return": "🔄"
        }.get(m.movement_type, "•")
        type_text = {
            "income": "Приход",
            "outcome": "Списание",
            "return": "Возврат"
        }.get(m.movement_type, m.movement_type)

        text += (
            f"{type_icon} {type_text}: {m.amount} кг\n"
            f"   📅 {m.created_at.strftime('%d.%m.%Y %H:%M')}\n"
        )
        if m.comment:
            text += f"   💬 {m.comment}\n"
        text += "\n"

    await callback.message.edit_text(text, reply_markup=builder.as_markup())
    await callback.answer()


@router.callback_query(F.data.startswith("income_product_"))
async def select_income_product(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    product_id = int(callback.data.split("_")[2])
    product = await get_product(session, product_id)

    await state.update_data(income_product_id=product_id)
    await state.set_state(WarehouseStates.enter_amount)

    await callback.message.answer(
        f"➕ <b>Приход товара</b>\n\n"
        f"Товар: <b>{product.name}</b>\n"
        f"Текущий остаток: <b>{product.stock} кг</b>\n\n"
        f"Введите количество прихода (кг):"
    )
    await callback.answer()


@router.message(WarehouseStates.enter_amount)
async def process_income_amount(message: Message, state: FSMContext, session: AsyncSession):
    try:
        amount = float(message.text.replace(",", "."))
        if amount <= 0:
            await message.answer("❌ Введите положительное число")
            return
    except ValueError:
        await message.answer("❌ Введите число. Например: 25.5")
        return

    data = await state.get_data()
    product_id = data['income_product_id']
    await state.clear()

    product = await get_product(session, product_id)
    old_stock = product.stock

    new_stock = await update_stock(
        session, product_id, amount, "income",
        comment=f"Приход от {message.from_user.full_name}",
        admin_telegram_id=message.from_user.id
    )

    await message.answer(
        f"✅ <b>Приход оформлен!</b>\n\n"
        f"Товар: <b>{product.name}</b>\n"
        f"Было: {old_stock} кг\n"
        f"Приход: +{amount} кг\n"
        f"Стало: <b>{new_stock} кг</b>"
    )

    # Проверяем низкий остаток
    low_products = await get_low_stock_products(session)
    low_names = [p.name for p in low_products if p.id != product_id]
    if low_names:
        await message.answer(
            f"⚠️ Ещё заканчиваются:\n" + "\n".join(f"• {n}" for n in low_names)
        )