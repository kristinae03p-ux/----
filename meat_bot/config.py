from dotenv import load_dotenv
import os

load_dotenv()

# Бот
BOT_TOKEN = os.getenv("BOT_TOKEN")
SUPER_ADMIN_ID = int(os.getenv("SUPER_ADMIN_ID"))

# База данных
DB_PATH = "bot.db"

# Оплата
CARD_NUMBER = os.getenv("CARD_NUMBER", "1234 5678 9012 3456")
CARD_HOLDER = os.getenv("CARD_HOLDER", "Иванов И.И.")

# Настройки бизнеса
MIN_ORDER_AMOUNT = int(os.getenv("MIN_ORDER_AMOUNT", 3000))
PREPAYMENT_PERCENT = int(os.getenv("PREPAYMENT_PERCENT", 30))
PAYMENT_DELAY_DAYS = int(os.getenv("PAYMENT_DELAY_DAYS", 7))
LOW_STOCK_THRESHOLD = float(os.getenv("LOW_STOCK_THRESHOLD", 5))