from aiogram.types import (
    ReplyKeyboardMarkup, KeyboardButton,
    InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder


def main_menu_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="📋 Каталог"),
        KeyboardButton(text="🛒 Корзина")
    )
    builder.row(
        KeyboardButton(text="📦 Мои заказы"),
        KeyboardButton(text="🔄 Повторить заказ")
    )
    builder.row(
        KeyboardButton(text="💰 Мои оплаты"),
        KeyboardButton(text="📄 Прайс-лист")
    )
    builder.row(
        KeyboardButton(text="👤 Мой профиль"),
        KeyboardButton(text="ℹ️ О нас / Контакты")
    )
    return builder.as_markup(resize_keyboard=True)


def categories_kb(categories: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        builder.button(
            text=f"{cat.emoji} {cat.name}",
            callback_data=f"cat_{cat.id}"
        )
    builder.adjust(2)
    return builder.as_markup()


def products_kb(products: list, category_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in products:
        stock_icon = "✅" if p.stock > 0 else "❌"
        builder.button(
            text=f"{stock_icon} {p.name} — {p.price}₽/кг",
            callback_data=f"product_{p.id}"
        )
    builder.button(text="◀️ Назад", callback_data="catalog")
    builder.adjust(1)
    return builder.as_markup()


def weight_kb(product_id: int, min_weight: float = 0.5, 
              max_weight: float = 999, unit: str = "kg") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    
    if unit == "kg":
        all_weights = [0.5, 1, 2, 3, 5, 10, 15, 20]
        weights = [w for w in all_weights if w >= min_weight and w <= max_weight]
        for w in weights:
            builder.button(
                text=f"{w} кг",
                callback_data=f"weight_{product_id}_{w}"
            )
    else:
        # Штуки/пачки
        all_pcs = [1, 5, 10, 20, 50, 100]
        pcs = [p for p in all_pcs if p >= min_weight and p <= max_weight]
        for p in pcs:
            builder.button(
                text=f"{int(p)} шт",
                callback_data=f"weight_{product_id}_{p}"
            )
    
    builder.button(text="✏️ Ввести вручную", callback_data=f"weight_manual_{product_id}")
    builder.button(text="◀️ Назад", callback_data=f"cat_back_{product_id}")
    builder.adjust(3)
    return builder.as_markup()


def cart_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📦 Оформить заказ", callback_data="checkout")
    builder.button(text="✏️ Изменить", callback_data="cart_edit")
    builder.button(text="❌ Очистить", callback_data="cart_clear")
    builder.button(text="📋 В каталог", callback_data="catalog")
    builder.adjust(1)
    return builder.as_markup()


def confirm_order_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Оформить заказ", callback_data="order_confirm")
    builder.button(text="❌ Отмена", callback_data="order_cancel")
    builder.adjust(1)
    return builder.as_markup()


def payment_method_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💵 Наличные при получении", callback_data="pay_cash")
    builder.button(text="💳 Перевод на карту", callback_data="pay_card")
    builder.button(text="🏦 На расчётный счёт", callback_data="pay_invoice")
    builder.adjust(1)
    return builder.as_markup()


def delivery_date_kb() -> InlineKeyboardMarkup:
    from datetime import datetime, timedelta
    builder = InlineKeyboardBuilder()
    now = datetime.now()
    
    # Проверяем есть ли ещё слоты сегодня (последний слот до 18:00)
    today = now.strftime("%d.%m.%Y")
    tomorrow = (now + timedelta(days=1)).strftime("%d.%m.%Y")
    day_after = (now + timedelta(days=2)).strftime("%d.%m.%Y")
    
    if now.hour < 18:
        builder.button(text=f"Сегодня ({today})", callback_data=f"date_{today}")
    
    builder.button(text=f"Завтра ({tomorrow})", callback_data=f"date_{tomorrow}")
    builder.button(text=f"Послезавтра ({day_after})", callback_data=f"date_{day_after}")
    builder.button(text="📅 Другая дата", callback_data="date_custom")
    builder.adjust(1)
    return builder.as_markup()


def delivery_time_kb(selected_date: str = None) -> InlineKeyboardMarkup:
    from datetime import datetime
    builder = InlineKeyboardBuilder()
    
    slots = [
        ("9:00 - 12:00", "9-12", 12),   # доступен если сейчас < 12:00
        ("12:00 - 15:00", "12-15", 15), # доступен если сейчас < 15:00
        ("15:00 - 18:00", "15-18", 18), # доступен если сейчас < 18:00
    ]
    
    now = datetime.now()
    today = now.strftime("%d.%m.%Y")
    is_today = selected_date == today
    
    available = []
    for label, cb, end_hour in slots:
        if is_today and now.hour >= end_hour:
            # Слот уже прошёл — пропускаем
            continue
        available.append((label, cb))
    
    if not available:
        # Все слоты на сегодня прошли — только кнопка назад
        builder.button(text="⚠️ На сегодня слотов нет — выберите другую дату", callback_data="no_slots")
        builder.button(text="◀️ Выбрать другую дату", callback_data="back_to_date")
        builder.adjust(1)
        return builder.as_markup()
    
    for label, cb in available:
        builder.button(text=label, callback_data=f"time_{cb}")
    builder.adjust(1)
    return builder.as_markup()


def send_payment_proof_kb(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="📸 Отправить подтверждение оплаты",
        callback_data=f"send_proof_{order_id}"
    )
    builder.adjust(1)
    return builder.as_markup()


def skip_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Пропустить ➡️", callback_data="skip")
    return builder.as_markup()


def back_to_main_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🏠 Главное меню", callback_data="main_menu")
    return builder.as_markup()

def main_menu_with_admin_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="📋 Каталог"),
        KeyboardButton(text="🛒 Корзина")
    )
    builder.row(
        KeyboardButton(text="📦 Мои заказы"),
        KeyboardButton(text="🔄 Повторить заказ")
    )
    builder.row(
        KeyboardButton(text="💰 Мои оплаты"),
        KeyboardButton(text="📄 Прайс-лист")
    )
    builder.row(
        KeyboardButton(text="👤 Мой профиль"),
        KeyboardButton(text="ℹ️ О нас / Контакты")
    )
    builder.row(
        KeyboardButton(text="🔧 Перейти в админ-панель")
    )
    return builder.as_markup(resize_keyboard=True)