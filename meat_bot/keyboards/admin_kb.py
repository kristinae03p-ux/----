from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from db.models import Order, Shop


def admin_main_menu_kb() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        KeyboardButton(text="📦 Товары"),
        KeyboardButton(text="📋 Заказы")
    )
    builder.row(
        KeyboardButton(text="📊 Склад"),
        KeyboardButton(text="👥 Клиенты")
    )
    builder.row(
        KeyboardButton(text="💰 Оплаты"),
        KeyboardButton(text="📢 Рассылка")
    )
    builder.row(
        KeyboardButton(text="📈 Статистика"),
        KeyboardButton(text="📥 Экспорт")
    )
    builder.row(
        KeyboardButton(text="⚙️ Настройки"),
        KeyboardButton(text="👤 Админы")
    )
    builder.row(
        KeyboardButton(text="🏪 Режим магазина")
    )
    return builder.as_markup(resize_keyboard=True)


def shop_approval_kb(shop_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить", callback_data=f"approve_shop_{shop_id}")
    builder.button(text="❌ Отклонить", callback_data=f"reject_shop_{shop_id}")
    builder.adjust(2)
    return builder.as_markup()


def order_management_kb(order_id: int, has_screenshot: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    
    if has_screenshot:
        builder.button(
            text="✅ Подтвердить предоплату",
            callback_data=f"confirm_prepay_{order_id}"
        )
    
    builder.button(
        text="📄 Отправить счёт PDF",
        callback_data=f"send_invoice_{order_id}"
    )
    builder.button(
        text="📦 Собирается",
        callback_data=f"status_{order_id}_assembling"
    )
    builder.button(
        text="🚗 В доставке",
        callback_data=f"status_{order_id}_delivering"
    )
    builder.button(
        text="✅ Доставлен",
        callback_data=f"status_{order_id}_delivered"
    )
    builder.button(
        text="💰 Оплачен полностью",
        callback_data=f"status_{order_id}_paid_full"
    )
    builder.button(
        text="❌ Отменить заказ",
        callback_data=f"status_{order_id}_cancelled"
    )
    builder.adjust(1)
    return builder.as_markup()


def products_admin_kb(products: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in products:
        status = "✅" if p.is_active else "🔴"
        builder.button(
            text=f"{status} {p.name} — {p.stock}кг",
            callback_data=f"admin_product_{p.id}"
        )
    builder.button(text="➕ Добавить товар", callback_data="admin_add_product")
    builder.button(text="📁 Категории", callback_data="admin_categories")
    builder.adjust(1)
    return builder.as_markup()


def product_actions_kb(product_id: int, is_active: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Редактировать", callback_data=f"edit_product_{product_id}")
    toggle_text = "🔴 Скрыть" if is_active else "✅ Показать"
    builder.button(text=toggle_text, callback_data=f"toggle_product_{product_id}")
    builder.button(text="❌ Удалить", callback_data=f"delete_product_{product_id}")
    builder.button(text="◀️ Назад", callback_data="admin_products_list")
    builder.adjust(2)
    return builder.as_markup()


def categories_admin_kb(categories: list) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        builder.button(
            text=f"{cat.emoji} {cat.name}",
            callback_data=f"admin_cat_{cat.id}"
        )
    builder.button(text="➕ Добавить категорию", callback_data="admin_add_category")
    builder.button(text="◀️ Назад", callback_data="admin_products_list")
    builder.adjust(2)
    return builder.as_markup()


def confirm_delete_kb(item_type: str, item_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Да, удалить", callback_data=f"confirm_delete_{item_type}_{item_id}")
    builder.button(text="❌ Отмена", callback_data="cancel_delete")
    builder.adjust(2)
    return builder.as_markup()


def broadcast_target_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="👥 Всем магазинам", callback_data="broadcast_all")
    builder.button(text="📊 Активным за 30 дней", callback_data="broadcast_active")
    builder.adjust(1)
    return builder.as_markup()


def confirm_broadcast_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🚀 Отправить", callback_data="broadcast_send")
    builder.button(text="❌ Отмена", callback_data="broadcast_cancel")
    builder.adjust(2)
    return builder.as_markup()


def settings_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    settings_list = [
        ("💳 Номер карты", "card_number"),
        ("👤 Владелец карты", "card_holder"),
        ("🏦 Название банка", "card_bank"),
        ("💰 Мин. сумма заказа", "min_order_amount"),
        ("📊 % предоплаты", "prepayment_percent"),
        ("📅 Дней отсрочки", "payment_delay_days"),
        ("⚠️ Порог остатка (кг)", "low_stock_threshold"),
        ("🏢 Название компании", "company_name"),
        ("📞 Телефон компании", "company_phone"),
        ("📍 Адрес компании", "company_address"),
    ]
    for text, key in settings_list:
        builder.button(text=text, callback_data=f"setting_{key}")
    builder.adjust(2)
    return builder.as_markup()


def payment_confirm_kb(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить оплату", callback_data=f"mark_paid_{order_id}")
    builder.adjust(1)
    return builder.as_markup()