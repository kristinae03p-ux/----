from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery
from db.crud import get_or_create_user
from db.database import async_session
from config import SUPER_ADMIN_ID
from db.models import UserRole


class RoleMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        user_obj = None
        if isinstance(event, Message):
            user_obj = event.from_user
        elif isinstance(event, CallbackQuery):
            user_obj = event.from_user

        if user_obj:
            async with async_session() as session:
                user = await get_or_create_user(
                    session,
                    telegram_id=user_obj.id,
                    username=user_obj.username,
                    full_name=user_obj.full_name
                )
                # Автоматически назначаем супер-админа
                if user_obj.id == SUPER_ADMIN_ID and user.role != UserRole.super_admin:
                    from db.crud import set_user_role
                    await set_user_role(session, user_obj.id, UserRole.super_admin)

                data["user"] = user

        return await handler(event, data)