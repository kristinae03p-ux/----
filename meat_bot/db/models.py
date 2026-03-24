from sqlalchemy import (
    Column, Integer, BigInteger, String, Float, 
    Boolean, DateTime, Text, ForeignKey, Enum
)
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime
import enum

Base = declarative_base()


# ===== ENUM СТАТУСЫ =====

class UserRole(str, enum.Enum):
    client = "client"
    admin = "admin"
    super_admin = "super_admin"


class ShopStatus(str, enum.Enum):
    pending = "pending"       # ожидает подтверждения
    approved = "approved"     # подтверждён
    rejected = "rejected"     # отклонён
    blocked = "blocked"       # заблокирован


class OrderStatus(str, enum.Enum):
    new = "new"                           # 🆕 Новый
    waiting_prepayment = "waiting_prepayment"  # ⏳ Ожидает предоплаты
    accepted = "accepted"                 # ✅ Принят
    assembling = "assembling"             # 📦 Собирается
    delivering = "delivering"             # 🚗 В доставке
    delivered = "delivered"               # ✅ Доставлен
    paid_full = "paid_full"               # 💰 Оплачен полностью
    cancelled = "cancelled"               # ❌ Отменён
    overdue = "overdue"                   # ⚠️ Просрочена оплата


class PaymentMethod(str, enum.Enum):
    cash = "cash"             # 💵 Наличные (предоплата 30%)
    card = "card"             # 💳 Перевод на карту (100%)
    invoice = "invoice"       # 🏦 Расчётный счёт (отсрочка 7 дней)


class PaymentStatus(str, enum.Enum):
    pending = "pending"       # ожидает
    confirmed = "confirmed"   # подтверждена
    overdue = "overdue"       # просрочена


# ===== ТАБЛИЦЫ =====

class User(Base):
    """Пользователи (все кто писал боту)"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    username = Column(String(100), nullable=True)
    full_name = Column(String(200), nullable=True)
    role = Column(Enum(UserRole), default=UserRole.client)
    created_at = Column(DateTime, default=datetime.now)

    shop = relationship("Shop", back_populates="user", uselist=False)


class Shop(Base):
    """Магазины / точки (клиенты B2B)"""
    __tablename__ = "shops"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True)
    
    shop_name = Column(String(200), nullable=False)       # Название магазина
    contact_name = Column(String(200), nullable=False)    # ФИО контакта
    phone = Column(String(20), nullable=False)            # Телефон
    address = Column(Text, nullable=False)                # Адрес доставки
    inn = Column(String(20), nullable=True)               # ИНН (опционально)
    
    status = Column(Enum(ShopStatus), default=ShopStatus.pending)
    reject_reason = Column(Text, nullable=True)
    
    created_at = Column(DateTime, default=datetime.now)
    approved_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="shop")
    orders = relationship("Order", back_populates="shop")


class Category(Base):
    """Категории товаров"""
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)        # Название
    emoji = Column(String(10), default="📦")          # Эмодзи
    sort_order = Column(Integer, default=0)           # Порядок сортировки
    is_active = Column(Boolean, default=True)

    products = relationship("Product", back_populates="category")


class Product(Base):
    """Товары"""
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    category_id = Column(Integer, ForeignKey("categories.id"))
    
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    photo_file_id = Column(String(200), nullable=True)      # Главное фото
    extra_photos = Column(Text, nullable=True)               # Доп. фото через запятую
    
    price = Column(Float, nullable=False)
    min_weight = Column(Float, default=0.5)
    stock = Column(Float, default=0.0)
    low_stock_threshold = Column(Float, default=5.0)
    
    unit = Column(String(10), default="kg")
    unit_label = Column(String(20), default="кг")
    
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    category = relationship("Category", back_populates="products")
    order_items = relationship("OrderItem", back_populates="product")


class Order(Base):
    """Заказы"""
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    shop_id = Column(Integer, ForeignKey("shops.id"))
    
    status = Column(Enum(OrderStatus), default=OrderStatus.new)
    payment_method = Column(Enum(PaymentMethod), nullable=True)
    payment_status = Column(Enum(PaymentStatus), default=PaymentStatus.pending)
    
    delivery_address = Column(Text, nullable=True)
    delivery_date = Column(String(50), nullable=True)    # Дата доставки
    delivery_time = Column(String(20), nullable=True)    # Временной слот
    comment = Column(Text, nullable=True)
    
    total_amount = Column(Float, default=0.0)            # Итоговая сумма
    prepayment_amount = Column(Float, default=0.0)       # Сумма предоплаты
    prepayment_screenshot = Column(String(200), nullable=True)  # file_id скрина
    
    payment_due_date = Column(DateTime, nullable=True)   # Срок оплаты (р/с)
    invoice_file_id = Column(String(200), nullable=True) # PDF счёт
    
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    shop = relationship("Shop", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    """Позиции в заказе"""
    __tablename__ = "order_items"

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    
    product_name = Column(String(200))
    price = Column(Float)
    weight = Column(Float)
    subtotal = Column(Float)
    is_preorder = Column(Boolean, default=False)    # под заказ

    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")

class CartItem(Base):
    """Корзина"""
    __tablename__ = "cart_items"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    weight = Column(Float, default=0.0)
    added_at = Column(DateTime, default=datetime.now)

    product = relationship("Product")
    user = relationship("User")


class StockMovement(Base):
    """История движения товаров на складе"""
    __tablename__ = "stock_movements"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    
    movement_type = Column(String(20))    # "income" / "outcome" / "return"
    amount = Column(Float)                # Количество (кг)
    comment = Column(Text, nullable=True) # Комментарий
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=True)
    
    created_at = Column(DateTime, default=datetime.now)
    created_by = Column(BigInteger, nullable=True)  # telegram_id админа


class Settings(Base):
    """Настройки бота (меняются через админку)"""
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True)
    key = Column(String(100), unique=True, nullable=False)
    value = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
