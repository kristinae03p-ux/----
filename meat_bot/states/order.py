from aiogram.fsm.state import State, StatesGroup

class OrderStates(StatesGroup):
    address = State()
    delivery_date = State()
    delivery_time = State()
    payment_method = State()
    comment = State()
    confirm = State()
    waiting_screenshot = State()

class CartStates(StatesGroup):
    entering_weight = State()