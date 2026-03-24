import io
import logging
from datetime import datetime, timedelta
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession

from db.crud import get_all_orders, get_all_shops, get_all_products, get_stock_movements
from db.models import OrderStatus, PaymentMethod
from filters.role_filter import IsAdmin

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


def export_main_kb():
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="📋 Заказы за период", callback_data="export_orders")
    builder.button(text="💰 Задолженности", callback_data="export_debts")
    builder.button(text="📊 Движение товаров", callback_data="export_stock")
    builder.button(text="👥 База клиентов", callback_data="export_clients")
    builder.adjust(1)
    return builder.as_markup()


def period_kb(prefix: str):
    from aiogram.utils.keyboard import InlineKeyboardBuilder
    builder = InlineKeyboardBuilder()
    builder.button(text="📅 Сегодня", callback_data=f"{prefix}_1")
    builder.button(text="📅 Неделя", callback_data=f"{prefix}_7")
    builder.button(text="📅 Месяц", callback_data=f"{prefix}_30")
    builder.button(text="📅 Всё время", callback_data=f"{prefix}_9999")
    builder.button(text="◀️ Назад", callback_data="export_back")
    builder.adjust(2)
    return builder.as_markup()


@router.message(F.text == "📥 Экспорт")
async def export_menu(message: Message):
    await message.answer(
        "📥 <b>Экспорт данных</b>\n\nВыберите тип:",
        reply_markup=export_main_kb()
    )


@router.callback_query(F.data == "export_back")
async def export_back(callback: CallbackQuery):
    await callback.message.edit_text(
        "📥 <b>Экспорт данных</b>\n\nВыберите тип:",
        reply_markup=export_main_kb()
    )
    await callback.answer()


@router.callback_query(F.data == "export_orders")
async def export_orders_period(callback: CallbackQuery):
    await callback.message.edit_text(
        "📋 Заказы — выберите период:",
        reply_markup=period_kb("exp_orders")
    )
    await callback.answer()


@router.callback_query(F.data == "export_debts")
async def export_debts_cb(callback: CallbackQuery, session: AsyncSession):
    await callback.answer("⏳ Генерирую файл...")
    orders = await get_all_orders(session)
    unpaid = [
        o for o in orders
        if o.status in [OrderStatus.accepted, OrderStatus.overdue]
        and o.payment_method == PaymentMethod.invoice
    ]
    file = generate_debts_excel(unpaid)
    await callback.message.answer_document(
        BufferedInputFile(file, filename=f"debts_{datetime.now().strftime('%d%m%Y')}.xlsx"),
        caption=f"💰 Задолженности — {len(unpaid)} записей"
    )


@router.callback_query(F.data == "export_stock")
async def export_stock_period(callback: CallbackQuery):
    await callback.message.edit_text(
        "📊 Движение товаров — выберите период:",
        reply_markup=period_kb("exp_stock")
    )
    await callback.answer()


@router.callback_query(F.data == "export_clients")
async def export_clients_cb(callback: CallbackQuery, session: AsyncSession):
    await callback.answer("⏳ Генерирую файл...")
    shops = await get_all_shops(session)
    file = generate_clients_excel(shops)
    await callback.message.answer_document(
        BufferedInputFile(file, filename=f"clients_{datetime.now().strftime('%d%m%Y')}.xlsx"),
        caption=f"👥 База клиентов — {len(shops)} магазинов"
    )


@router.callback_query(F.data.startswith("exp_orders_"))
async def export_orders_cb(callback: CallbackQuery, session: AsyncSession):
    days = int(callback.data.split("_")[2])
    await callback.answer("⏳ Генерирую файл...")
    from_date = datetime.now() - timedelta(days=days)
    orders = await get_all_orders(session)
    if days < 9999:
        orders = [o for o in orders if o.created_at >= from_date]
    file = generate_orders_excel(orders)
    period_text = {1: "сегодня", 7: "неделя", 30: "месяц", 9999: "всё время"}.get(days, f"{days} дн.")
    await callback.message.answer_document(
        BufferedInputFile(file, filename=f"orders_{datetime.now().strftime('%d%m%Y')}.xlsx"),
        caption=f"📋 Заказы ({period_text}) — {len(orders)} записей"
    )


@router.callback_query(F.data.startswith("exp_stock_"))
async def export_stock_cb(callback: CallbackQuery, session: AsyncSession):
    days = int(callback.data.split("_")[2])
    await callback.answer("⏳ Генерирую файл...")
    products = await get_all_products(session, only_active=False)
    all_movements = []
    from_date = datetime.now() - timedelta(days=days)
    for p in products:
        movements = await get_stock_movements(session, p.id, limit=1000)
        for m in movements:
            if days >= 9999 or m.created_at >= from_date:
                all_movements.append((p.name, m))
    file = generate_stock_excel(all_movements, products)
    period_text = {1: "сегодня", 7: "неделя", 30: "месяц", 9999: "всё время"}.get(days, f"{days} дн.")
    await callback.message.answer_document(
        BufferedInputFile(file, filename=f"stock_{datetime.now().strftime('%d%m%Y')}.xlsx"),
        caption=f"📊 Движение товаров ({period_text})"
    )


# ===== ГЕНЕРАЦИЯ EXCEL =====

def style_header(ws, headers: list, fill_color="2E86AB"):
    fill = PatternFill(start_color=fill_color, end_color=fill_color, fill_type="solid")
    font = Font(bold=True, color="FFFFFF")
    for col, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = font
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")


def generate_orders_excel(orders: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Заказы"

    headers = ["№", "Дата", "Магазин", "Контакт", "Телефон", "Товары", "Сумма", "Оплата", "Статус", "Доставка"]
    style_header(ws, headers)

    STATUS_TEXT = {
        "new": "Новый", "waiting_prepayment": "Ожидает предоплаты",
        "accepted": "Принят", "assembling": "Собирается",
        "delivering": "В доставке", "delivered": "Доставлен",
        "paid_full": "Оплачен", "cancelled": "Отменён", "overdue": "Просрочен"
    }
    METHOD_TEXT = {
        "cash": "Наличные", "card": "Карта", "invoice": "Расч. счёт"
    }

    for row, order in enumerate(orders, 2):
        items_str = "; ".join([f"{i.product_name} {i.weight}кг" for i in order.items])
        ws.cell(row=row, column=1, value=order.id)
        ws.cell(row=row, column=2, value=order.created_at.strftime("%d.%m.%Y %H:%M"))
        ws.cell(row=row, column=3, value=order.shop.shop_name if order.shop else "—")
        ws.cell(row=row, column=4, value=order.shop.contact_name if order.shop else "—")
        ws.cell(row=row, column=5, value=order.shop.phone if order.shop else "—")
        ws.cell(row=row, column=6, value=items_str)
        ws.cell(row=row, column=7, value=order.total_amount)
        ws.cell(row=row, column=8, value=METHOD_TEXT.get(order.payment_method.value if order.payment_method else "", "—"))
        ws.cell(row=row, column=9, value=STATUS_TEXT.get(order.status.value, order.status.value))
        ws.cell(row=row, column=10, value=f"{order.delivery_date} {order.delivery_time}")

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_debts_excel(orders: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Задолженности"

    headers = ["№ заказа", "Дата", "Магазин", "Телефон", "Сумма", "Срок оплаты", "Просрочено (дн.)"]
    style_header(ws, headers, fill_color="C0392B")

    now = datetime.now()
    for row, order in enumerate(orders, 2):
        overdue_days = ""
        if order.payment_due_date and order.payment_due_date < now:
            overdue_days = (now - order.payment_due_date).days

        ws.cell(row=row, column=1, value=order.id)
        ws.cell(row=row, column=2, value=order.created_at.strftime("%d.%m.%Y"))
        ws.cell(row=row, column=3, value=order.shop.shop_name if order.shop else "—")
        ws.cell(row=row, column=4, value=order.shop.phone if order.shop else "—")
        ws.cell(row=row, column=5, value=order.total_amount)
        ws.cell(row=row, column=6, value=order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—")
        ws.cell(row=row, column=7, value=overdue_days)

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 35)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_clients_excel(shops: list) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Клиенты"

    headers = ["ID", "Магазин", "Контакт", "Телефон", "Адрес", "ИНН", "Статус", "Дата регистрации"]
    style_header(ws, headers, fill_color="27AE60")

    STATUS_TEXT = {
        "pending": "На рассмотрении", "approved": "Активен",
        "rejected": "Отклонён", "blocked": "Заблокирован"
    }

    for row, shop in enumerate(shops, 2):
        ws.cell(row=row, column=1, value=shop.id)
        ws.cell(row=row, column=2, value=shop.shop_name)
        ws.cell(row=row, column=3, value=shop.contact_name)
        ws.cell(row=row, column=4, value=shop.phone)
        ws.cell(row=row, column=5, value=shop.address)
        ws.cell(row=row, column=6, value=shop.inn or "—")
        ws.cell(row=row, column=7, value=STATUS_TEXT.get(shop.status.value, shop.status.value))
        ws.cell(row=row, column=8, value=shop.created_at.strftime("%d.%m.%Y") if shop.created_at else "—")

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_stock_excel(movements: list, products: list) -> bytes:
    wb = openpyxl.Workbook()

    # Лист 1 — текущие остатки
    ws1 = wb.active
    ws1.title = "Остатки"
    style_header(ws1, ["Товар", "Категория", "Остаток (кг)", "Цена", "Статус"], fill_color="8E44AD")
    for row, p in enumerate(products, 2):
        ws1.cell(row=row, column=1, value=p.name)
        ws1.cell(row=row, column=2, value=p.category.name if p.category else "—")
        ws1.cell(row=row, column=3, value=p.stock)
        ws1.cell(row=row, column=4, value=p.price)
        ws1.cell(row=row, column=5, value="Активен" if p.is_active else "Скрыт")

    # Лист 2 — движения
    ws2 = wb.create_sheet("Движение")
    style_header(ws2, ["Дата", "Товар", "Тип", "Количество (кг)", "Комментарий"], fill_color="E67E22")
    TYPE_TEXT = {"income": "Приход", "outcome": "Списание", "return": "Возврат"}
    for row, (product_name, m) in enumerate(movements, 2):
        ws2.cell(row=row, column=1, value=m.created_at.strftime("%d.%m.%Y %H:%M"))
        ws2.cell(row=row, column=2, value=product_name)
        ws2.cell(row=row, column=3, value=TYPE_TEXT.get(m.movement_type, m.movement_type))
        ws2.cell(row=row, column=4, value=m.amount)
        ws2.cell(row=row, column=5, value=m.comment or "—")

    for ws in [ws1, ws2]:
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()