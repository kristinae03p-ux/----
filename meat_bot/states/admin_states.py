from aiogram.fsm.state import State, StatesGroup

class AddProductStates(StatesGroup):
    category = State()
    name = State()
    description = State()
    unit = State()
    photo = State()
    price = State()
    min_weight = State()
    stock = State()

class AddCategoryStates(StatesGroup):
    name = State()
    emoji = State()

class EditProductStates(StatesGroup):
    enter_value = State()
    enter_photo = State()
    enter_category = State()

class WarehouseStates(StatesGroup):
    select_product = State()
    enter_amount = State()

class BroadcastStates(StatesGroup):
    text = State()
    photo = State()
    confirm = State()

class SettingsStates(StatesGroup):
    select_setting = State()
    enter_value = State()

class RejectShopStates(StatesGroup):
    reason = State()