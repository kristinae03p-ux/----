import io
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False
    logger.warning("⚠️ reportlab не установлен. PDF счета недоступны.")


def generate_invoice_pdf(order, settings: dict) -> bytes:
    """Генерирует PDF счёт для заказа"""
    if not REPORTLAB_AVAILABLE:
        raise ImportError("reportlab не установлен. pip install reportlab")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=2*cm,
        leftMargin=2*cm,
        topMargin=2*cm,
        bottomMargin=2*cm
    )

    styles = getSampleStyleSheet()
    story = []

    # Заголовок
    title_style = ParagraphStyle(
        'Title',
        parent=styles['Title'],
        fontSize=18,
        spaceAfter=20,
        alignment=1  # center
    )
    story.append(Paragraph(f"СЧЁТ НА ОПЛАТУ № {order.id}", title_style))
    story.append(Spacer(1, 0.5*cm))

    # Дата и срок
    due_date = order.payment_due_date.strftime("%d.%m.%Y") if order.payment_due_date else "—"
    date_str = order.created_at.strftime("%d.%m.%Y")

    info_data = [
        ["Дата:", date_str],
        ["Срок оплаты:", due_date],
        ["Отсрочка:", f"{settings.get('payment_delay_days', 7)} дней"],
    ]
    info_table = Table(info_data, colWidths=[5*cm, 10*cm])
    info_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 11),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 0.5*cm))

    # Поставщик и покупатель
    company_name = settings.get("company_name", "Компания")
    company_phone = settings.get("company_phone", "—")
    company_address = settings.get("company_address", "—")

    parties_data = [
        ["ПОСТАВЩИК:", "ПОКУПАТЕЛЬ:"],
        [company_name, order.shop.shop_name],
        [f"Тел: {company_phone}", f"Контакт: {order.shop.contact_name}"],
        [company_address, f"Тел: {order.shop.phone}"],
        ["", f"Адрес: {order.shop.address}"],
    ]
    if order.shop.inn:
        parties_data.append(["", f"ИНН: {order.shop.inn}"])

    parties_table = Table(parties_data, colWidths=[8*cm, 8*cm])
    parties_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2E86AB')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(parties_table)
    story.append(Spacer(1, 0.7*cm))

    # Таблица товаров
    items_header = ["№", "Наименование", "Кол-во (кг)", "Цена (₽/кг)", "Сумма (₽)"]
    items_data = [items_header]

    for idx, item in enumerate(order.items, 1):
        items_data.append([
            str(idx),
            item.product_name,
            str(item.weight),
            f"{item.price:.0f}",
            f"{item.subtotal:.0f}",
        ])

    # Итого
    items_data.append(["", "", "", "ИТОГО:", f"{order.total_amount:.0f} ₽"])

    col_widths = [1*cm, 7*cm, 3*cm, 3*cm, 3*cm]
    items_table = Table(items_data, colWidths=col_widths)
    items_table.setStyle(TableStyle([
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2E86AB')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -2), 0.5, colors.grey),
        ('ALIGN', (2, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (3, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (3, -1), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.white, colors.HexColor('#F5F5F5')]),
    ]))
    story.append(items_table)
    story.append(Spacer(1, 0.7*cm))

    # Реквизиты для оплаты
    card_number = settings.get("card_number", "—")
    card_holder = settings.get("card_holder", "—")
    card_bank = settings.get("card_bank", "—")

    pay_style = ParagraphStyle(
        'Pay',
        parent=styles['Normal'],
        fontSize=10,
        spaceAfter=6,
        borderColor=colors.HexColor('#2E86AB'),
        borderWidth=1,
        borderPadding=8,
        backColor=colors.HexColor('#EBF5FB'),
    )
    story.append(Paragraph(
        f"<b>Реквизиты для оплаты:</b><br/>"
        f"Банк: {card_bank}<br/>"
        f"Карта: {card_number}<br/>"
        f"Получатель: {card_holder}<br/>"
        f"Сумма: <b>{order.total_amount:.0f} ₽</b><br/>"
        f"Срок оплаты: <b>{due_date}</b>",
        pay_style
    ))
    story.append(Spacer(1, 0.5*cm))

    # Подпись
    sign_style = ParagraphStyle(
        'Sign',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors.grey
    )
    story.append(Paragraph(
        f"Счёт сформирован автоматически {datetime.now().strftime('%d.%m.%Y %H:%M')}",
        sign_style
    ))

    doc.build(story)
    return buf.getvalue()