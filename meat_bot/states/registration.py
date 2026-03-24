from aiogram.fsm.state import State, StatesGroup

class RegistrationStates(StatesGroup):
    shop_name = State()
    contact_name = State()
    phone = State()
    address = State()
    inn = State()

class EditProfileStates(StatesGroup):
    select_field = State()
    enter_value = State()