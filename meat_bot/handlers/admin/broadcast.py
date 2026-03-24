import logging
from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta

from db.crud import get_all_shops, get_shop_orders
from filters.role_filter import IsAdmin
from states.admin_states import BroadcastStates
from keyboards.admin_kb import broadcast_target_kb, confirm_broadcast_kb

router = Router()
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())
logger = logging.getLogger(__name__)


@router.message(F.text == "📢 Рассылка")
async def broadcast_start(message: Message, state: FSMContext):
    await state.set_state(BroadcastStates.text)
    await message.answer(
        "📢 <b>Новая рассылка</b>\n\n"
        "Шаг 1/3: Введите текст сообщения:"
    )


@router.message(BroadcastStates.text)
async def broadcast_text(message: Message, state: FSMContext):
    await state.update_data(text=message.text)
    await state.set_state(BroadcastStates.photo)
    await message.answer(
        "Шаг 2/3: Отправьте фото (или напишите 'пропустить'):"
    )


@router.message(BroadcastStates.photo)
async def broadcast_photo(message: Message, state: FSMContext):
    if message.photo:
        await state.update_data(photo=message.photo[-1].file_id)
    else:
        await state.update_data(photo=None)

    data = await state.get_data()
    preview = f"📢 <b>Предпросмотр:</b>\n\n{data['text']}"

    await state.set_state(BroadcastStates.confirm)

    if data.get('photo'):
        await message.answer_photo(
            data['photo'],
            caption=preview,
            reply_markup=broadcast_target_kb()
        )
    else:
        await message.answer(preview, reply_markup=broadcast_target_kb())


@router.callback_query(F.data.startswith("broadcast_"), BroadcastStates.confirm)
async def broadcast_send(callback: CallbackQuery, state: FSMContext, session: AsyncSession):
    data = await state.get_data()
    await state.clear()

    target = callback.data  # broadcast_all или broadcast_active

    # Получаем магазины
    from db.models import ShopStatus
    all_shops = await get_all_shops(session, status=ShopStatus.approved)

    if target == "broadcast_active":
        # Только активные за 30 дней
        cutoff = datetime.now() - timedelta(days=30)
        active_shops = []
        for shop in all_shops:
            orders = await get_shop_orders(session, shop.id, limit=5)
            if orders and orders[0].created_at >= cutoff:
                active_shops.append(shop)
        shops = active_shops
    else:
        shops = all_shops

    await callback.message.edit_reply_markup()
    status_msg = await callback.message.answer(
        f"📤 Отправляю рассылку {len(shops)} магазинам..."
    )

    sent = 0
    failed = 0

    for shop in shops:
        try:
            if data.get('photo'):
                await callback.bot.send_photo(
                    shop.user.telegram_id,
                    data['photo'],
                    caption=data['text']
                )
            else:
                await callback.bot.send_message(
                    shop.user.telegram_id,
                    data['text']
                )
            sent += 1
        except Exception as e:
            logger.error(f"Ошибка рассылки магазину {shop.shop_name}: {e}")
            failed += 1

    await status_msg.edit_text(
        f"✅ <b>Рассылка завершена!</b>\n\n"
        f"📤 Отправлено: {sent}\n"
        f"❌ Не доставлено: {failed}\n"
        f"📊 Всего: {len(shops)}"
    )
    await callback.answer()


@router.callback_query(F.data == "broadcast_cancel", BroadcastStates.confirm)
async def broadcast_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Рассылка отменена.")
    await callback.answer()