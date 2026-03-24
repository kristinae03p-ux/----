from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, func, and_, or_
from sqlalchemy.orm import selectinload
from db.models import (
    User, Shop, Category, Product, Order, OrderItem,
    CartItem, StockMovement, Settings,
    UserRole, ShopStatus, OrderStatus, PaymentMethod, PaymentStatus
)
from datetime import datetime, timedelta
from typing import Optional, List
import logging

logger = logging.getLogger(__name__)


# ===== НАСТРОЙКИ =====

async def get_setting(session: AsyncSession, key: str) -> Optional[str]:
    result = await session.execute(select(Settings).where(Settings.key == key))
    setting = result.scalar_one_or_none()
    return setting.value if setting else None


async def set_setting(session: AsyncSession, key: str, value: str):
    result = await session.execute(select(Settings).where(Settings.key == key))
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = value
    else:
        session.add(Settings(key=key, value=value))
    await session.commit()


async def get_all_settings(session: AsyncSession) -> dict:
    result = await session.execute(select(Settings))
    settings = result.scalars().all()
    return {s.key: s.value for s in settings}


# ===== ПОЛЬЗОВАТЕЛИ =====

async def get_user(session: AsyncSession, telegram_id: int) -> Optional[User]:
    result = await session.execute(
        select(User).where(User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def create_user(session: AsyncSession, telegram_id: int,
                      username: str = None, full_name: str = None) -> User:
    user = User(telegram_id=telegram_id, username=username, full_name=full_name)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def get_or_create_user(session: AsyncSession, telegram_id: int,
                              username: str = None, full_name: str = None) -> User:
    user = await get_user(session, telegram_id)
    if not user:
        user = await create_user(session, telegram_id, username, full_name)
    return user


async def set_user_role(session: AsyncSession, telegram_id: int, role: UserRole):
    await session.execute(
        update(User).where(User.telegram_id == telegram_id).values(role=role)
    )
    await session.commit()


async def get_all_admins(session: AsyncSession) -> List[User]:
    result = await session.execute(
        select(User).where(User.role.in_([UserRole.admin, UserRole.super_admin]))
    )
    return result.scalars().all()


# ===== МАГАЗИНЫ =====

async def get_shop_by_user(session: AsyncSession, telegram_id: int) -> Optional[Shop]:
    result = await session.execute(
        select(Shop).join(User).where(User.telegram_id == telegram_id)
        .options(selectinload(Shop.user))
    )
    return result.scalar_one_or_none()


async def create_shop(session: AsyncSession, telegram_id: int,
                      shop_name: str, contact_name: str,
                      phone: str, address: str, inn: str = None) -> Shop:
    user = await get_user(session, telegram_id)
    shop = Shop(
        user_id=user.id,
        shop_name=shop_name,
        contact_name=contact_name,
        phone=phone,
        address=address,
        inn=inn
    )
    session.add(shop)
    await session.commit()
    await session.refresh(shop)
    return shop


async def get_pending_shops(session: AsyncSession) -> List[Shop]:
    result = await session.execute(
        select(Shop).where(Shop.status == ShopStatus.pending)
        .options(selectinload(Shop.user))
    )
    return result.scalars().all()


async def approve_shop(session: AsyncSession, shop_id: int):
    await session.execute(
        update(Shop).where(Shop.id == shop_id).values(
            status=ShopStatus.approved,
            approved_at=datetime.now()
        )
    )
    await session.commit()


async def reject_shop(session: AsyncSession, shop_id: int, reason: str = None):
    await session.execute(
        update(Shop).where(Shop.id == shop_id).values(
            status=ShopStatus.rejected,
            reject_reason=reason
        )
    )
    await session.commit()


async def get_all_shops(session: AsyncSession, status: ShopStatus = None) -> List[Shop]:
    query = select(Shop).options(selectinload(Shop.user))
    if status:
        query = query.where(Shop.status == status)
    result = await session.execute(query)
    return result.scalars().all()


async def get_shop_by_id(session: AsyncSession, shop_id: int) -> Optional[Shop]:
    result = await session.execute(
        select(Shop).where(Shop.id == shop_id)
        .options(selectinload(Shop.user))
    )
    return result.scalar_one_or_none()


# ===== КАТЕГОРИИ =====

async def get_categories(session: AsyncSession, only_active: bool = True) -> List[Category]:
    query = select(Category).order_by(Category.sort_order, Category.id)
    if only_active:
        query = query.where(Category.is_active == True)
    result = await session.execute(query)
    return result.scalars().all()


async def create_category(session: AsyncSession, name: str, emoji: str = "📦") -> Category:
    category = Category(name=name, emoji=emoji)
    session.add(category)
    await session.commit()
    await session.refresh(category)
    return category


async def update_category(session: AsyncSession, category_id: int, **kwargs):
    await session.execute(
        update(Category).where(Category.id == category_id).values(**kwargs)
    )
    await session.commit()


async def delete_category(session: AsyncSession, category_id: int):
    # Скрываем все товары этой категории
    await session.execute(
        update(Product).where(Product.category_id == category_id).values(is_active=False)
    )
    await session.execute(delete(Category).where(Category.id == category_id))
    await session.commit()


async def get_category(session: AsyncSession, category_id: int) -> Optional[Category]:
    result = await session.execute(
        select(Category).where(Category.id == category_id)
    )
    return result.scalar_one_or_none()


# ===== ТОВАРЫ =====

async def get_products_by_category(session: AsyncSession, category_id: int,
                                    only_active: bool = True) -> List[Product]:
    query = select(Product).where(Product.category_id == category_id)
    if only_active:
        query = query.where(Product.is_active == True)
    query = query.order_by(Product.name)
    result = await session.execute(query)
    return result.scalars().all()


async def get_product(session: AsyncSession, product_id: int) -> Optional[Product]:
    result = await session.execute(
        select(Product).where(Product.id == product_id)
        .options(selectinload(Product.category))
    )
    return result.scalar_one_or_none()


async def create_product(session: AsyncSession, category_id: int, name: str,
                          price: float, stock: float, description: str = None,
                          photo_file_id: str = None, min_weight: float = 0.5,
                          low_stock_threshold: float = 5.0,
                          unit: str = "kg", unit_label: str = "кг") -> Product:
    product = Product(
        category_id=category_id,
        name=name,
        description=description,
        photo_file_id=photo_file_id,
        price=price,
        min_weight=min_weight,
        stock=stock,
        low_stock_threshold=low_stock_threshold,
        unit=unit,
        unit_label=unit_label
    )
    session.add(product)
    await session.commit()
    await session.refresh(product)
    return product


async def update_product(session: AsyncSession, product_id: int, **kwargs):
    kwargs['updated_at'] = datetime.now()
    await session.execute(
        update(Product).where(Product.id == product_id).values(**kwargs)
    )
    await session.commit()


async def get_all_products(session: AsyncSession, only_active: bool = False) -> List[Product]:
    query = select(Product).options(selectinload(Product.category))
    if only_active:
        query = query.where(Product.is_active == True)
    query = query.order_by(Product.category_id, Product.name)
    result = await session.execute(query)
    return result.scalars().all()


async def update_stock(session: AsyncSession, product_id: int,
                       amount: float, movement_type: str,
                       order_id: int = None, comment: str = None,
                       admin_telegram_id: int = None):
    product = await get_product(session, product_id)
    if not product:
        return None

    if movement_type == "income":
        new_stock = round(product.stock + amount, 3)
    elif movement_type == "outcome":
        new_stock = round(product.stock - amount, 3)
    elif movement_type == "return":
        new_stock = round(product.stock + amount, 3)
    else:
        new_stock = product.stock

    new_stock = max(0.0, new_stock)

    await session.execute(
        update(Product).where(Product.id == product_id).values(stock=new_stock)
    )

    movement = StockMovement(
        product_id=product_id,
        movement_type=movement_type,
        amount=amount,
        comment=comment,
        order_id=order_id,
        created_by=admin_telegram_id
    )
    session.add(movement)
    await session.commit()
    return new_stock


async def get_low_stock_products(session: AsyncSession) -> List[Product]:
    result = await session.execute(
        select(Product).where(
            and_(
                Product.is_active == True,
                Product.stock <= Product.low_stock_threshold
            )
        )
    )
    return result.scalars().all()


async def get_stock_movements(session: AsyncSession, product_id: int,
                               limit: int = 20) -> List[StockMovement]:
    result = await session.execute(
        select(StockMovement)
        .where(StockMovement.product_id == product_id)
        .order_by(StockMovement.created_at.desc())
        .limit(limit)
    )
    return result.scalars().all()


# ===== КОРЗИНА =====

async def get_cart(session: AsyncSession, telegram_id: int) -> List[CartItem]:
    user = await get_user(session, telegram_id)
    if not user:
        return []
    result = await session.execute(
        select(CartItem)
        .where(CartItem.user_id == user.id)
        .options(selectinload(CartItem.product))
    )
    items = result.scalars().all()
    return [i for i in items if i.product is not None]


async def add_to_cart(session: AsyncSession, telegram_id: int,
                      product_id: int, weight: float) -> CartItem:
    user = await get_user(session, telegram_id)
    result = await session.execute(
        select(CartItem).where(
            and_(CartItem.user_id == user.id, CartItem.product_id == product_id)
        )
    )
    item = result.scalar_one_or_none()
    if item:
        item.weight = round(item.weight + weight, 3)
    else:
        item = CartItem(user_id=user.id, product_id=product_id, weight=weight)
        session.add(item)
    await session.commit()
    return item


async def update_cart_item(session: AsyncSession, cart_item_id: int, weight: float):
    await session.execute(
        update(CartItem).where(CartItem.id == cart_item_id).values(weight=weight)
    )
    await session.commit()


async def remove_from_cart(session: AsyncSession, cart_item_id: int):
    await session.execute(delete(CartItem).where(CartItem.id == cart_item_id))
    await session.commit()


async def clear_cart(session: AsyncSession, telegram_id: int):
    user = await get_user(session, telegram_id)
    if user:
        await session.execute(delete(CartItem).where(CartItem.user_id == user.id))
        await session.commit()


# ===== ЗАКАЗЫ =====

async def create_order(session: AsyncSession, shop_id: int,
                       items: list, payment_method: PaymentMethod,
                       delivery_address: str, delivery_date: str,
                       delivery_time: str, comment: str = None) -> Order:
    total = sum(round(i['weight'] * i['price'], 2) for i in items)

    order = Order(
        shop_id=shop_id,
        payment_method=payment_method,
        delivery_address=delivery_address,
        delivery_date=delivery_date,
        delivery_time=delivery_time,
        comment=comment,
        total_amount=total,
    )

    if payment_method == PaymentMethod.invoice:
        order.payment_due_date = datetime.now() + timedelta(days=7)
        order.status = OrderStatus.accepted
    elif payment_method == PaymentMethod.cash:
        order.status = OrderStatus.waiting_prepayment
        order.prepayment_amount = round(total * 0.30, 2)
    elif payment_method == PaymentMethod.card:
        order.status = OrderStatus.waiting_prepayment
        order.prepayment_amount = total

    session.add(order)
    await session.flush()

    for i in items:
        item = OrderItem(
            order_id=order.id,
            product_id=i['product_id'],
            product_name=i['name'],
            price=i['price'],
            weight=i['weight'],
            subtotal=round(i['weight'] * i['price'], 2)
        )
        session.add(item)

    await session.commit()
    await session.refresh(order)
    return order


async def get_order(session: AsyncSession, order_id: int) -> Optional[Order]:
    result = await session.execute(
        select(Order).where(Order.id == order_id)
        .options(
            selectinload(Order.items),
            selectinload(Order.shop).selectinload(Shop.user)
        )
    )
    return result.scalar_one_or_none()


async def get_shop_orders(session: AsyncSession, shop_id: int,
                          limit: int = 10) -> List[Order]:
    result = await session.execute(
        select(Order).where(Order.shop_id == shop_id)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    return result.scalars().all()


async def get_all_orders(session: AsyncSession,
                          status: OrderStatus = None) -> List[Order]:
    query = select(Order).options(
        selectinload(Order.items),
        selectinload(Order.shop).selectinload(Shop.user)
    ).order_by(Order.created_at.desc())
    if status:
        query = query.where(Order.status == status)
    result = await session.execute(query)
    return result.scalars().all()


async def update_order_status(session: AsyncSession, order_id: int,
                               status: OrderStatus):
    await session.execute(
        update(Order).where(Order.id == order_id).values(
            status=status,
            updated_at=datetime.now()
        )
    )
    await session.commit()


async def set_payment_screenshot(session: AsyncSession, order_id: int,
                                  file_id: str):
    await session.execute(
        update(Order).where(Order.id == order_id).values(
            prepayment_screenshot=file_id,
            updated_at=datetime.now()
        )
    )
    await session.commit()


async def get_overdue_orders(session: AsyncSession) -> List[Order]:
    result = await session.execute(
        select(Order).where(
            and_(
                Order.payment_method == PaymentMethod.invoice,
                Order.status == OrderStatus.accepted,
                Order.payment_due_date < datetime.now()
            )
        ).options(
            selectinload(Order.shop).selectinload(Shop.user)
        )
    )
    return result.scalars().all()


async def get_orders_due_tomorrow(session: AsyncSession) -> List[Order]:
    tomorrow_start = datetime.now().replace(hour=0, minute=0, second=0) + timedelta(days=1)
    tomorrow_end = tomorrow_start + timedelta(days=1)
    result = await session.execute(
        select(Order).where(
            and_(
                Order.payment_method == PaymentMethod.invoice,
                Order.status == OrderStatus.accepted,
                Order.payment_due_date >= tomorrow_start,
                Order.payment_due_date < tomorrow_end
            )
        ).options(
            selectinload(Order.shop).selectinload(Shop.user)
        )
    )
    return result.scalars().all()


# ===== СТАТИСТИКА =====

async def get_stats(session: AsyncSession, days: int = 1) -> dict:
    from_date = datetime.now() - timedelta(days=days)
    orders_result = await session.execute(
        select(func.count(Order.id), func.sum(Order.total_amount))
        .where(Order.created_at >= from_date)
        .where(Order.status != OrderStatus.cancelled)
    )
    count, revenue = orders_result.fetchone()
    return {
        "orders_count": count or 0,
        "revenue": revenue or 0,
        "avg_check": round((revenue or 0) / (count or 1), 2)
    }


async def get_top_products(session: AsyncSession, days: int = 7, limit: int = 5) -> list:
    from_date = datetime.now() - timedelta(days=days)
    result = await session.execute(
        select(
            OrderItem.product_name,
            func.sum(OrderItem.weight).label("total_weight"),
            func.sum(OrderItem.subtotal).label("total_sum")
        )
        .join(Order)
        .where(Order.created_at >= from_date)
        .where(Order.status != OrderStatus.cancelled)
        .group_by(OrderItem.product_name)
        .order_by(func.sum(OrderItem.subtotal).desc())
        .limit(limit)
    )
    return result.fetchall()


async def get_top_shops(session: AsyncSession, days: int = 7, limit: int = 5) -> list:
    from_date = datetime.now() - timedelta(days=days)
    result = await session.execute(
        select(
            Shop.shop_name,
            func.sum(Order.total_amount).label("total_sum")
        )
        .join(Order)
        .where(Order.created_at >= from_date)
        .where(Order.status != OrderStatus.cancelled)
        .group_by(Shop.shop_name)
        .order_by(func.sum(Order.total_amount).desc())
        .limit(limit)
    )
    return result.fetchall()


async def get_total_debt(session: AsyncSession) -> float:
    result = await session.execute(
        select(func.sum(Order.total_amount))
        .where(
            and_(
                Order.payment_method == PaymentMethod.invoice,
                Order.status.in_([OrderStatus.accepted, OrderStatus.overdue])
            )
        )
    )
    total = result.scalar()
    return total or 0.0