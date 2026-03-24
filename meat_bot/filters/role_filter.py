from aiogram.filters import BaseFilter
from aiogram.types import Message, CallbackQuery
from db.crud import get_user
from db.models import UserRole
from db.database import async_session


class IsAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        async with async_session() as session:
            user = await get_user(session, event.from_user.id)
            if not user:
                return False
            return user.role in [UserRole.admin, UserRole.super_admin]


class IsSuperAdmin(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        async with async_session() as session:
            user = await get_user(session, event.from_user.id)
            if not user:
                return False
            return user.role == UserRole.super_admin


class IsApprovedClient(BaseFilter):
    async def __call__(self, event: Message | CallbackQuery) -> bool:
        async with async_session() as session:
            user = await get_user(session, event.from_user.id)
            if not user:
                return False
            if user.role in [UserRole.admin, UserRole.super_admin]:
                return True
            from db.crud import get_shop_by_user
            shop = await get_shop_by_user(session, event.from_user.id)
            return shop is not None and shop.status.value == "approved"