import telebot
from telebot import types
import os.path
import pickle
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from dotenv import load_dotenv
from datetime import datetime

# Данные с .env
load_dotenv()
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")
TELEBOT = os.getenv("TELEBOT")


# Класс для работы с Google Sheets
class GoogleSheet:
    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
    SPREADSHEET_ID = SPREADSHEET_ID
    service = None

    def __init__(self):
        self.authenticate()

    def authenticate(self):
        creds = None
        if os.path.exists("token.pickle"):
            with open('token.pickle', 'rb') as token:
                creds = pickle.load(token)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file('credentials.json', self.SCOPES)
                creds = flow.run_local_server(port=0)
            with open("token.pickle", 'wb') as token:
                pickle.dump(creds, token)

        self.service = build('sheets', 'v4', credentials=creds)

    def update_range_values(self, range_name, values):
        body = {
            'valueInputOption': 'USER_ENTERED',
            'data': [{'range': range_name, 'values': values}]
        }
        result = self.service.spreadsheets().values().batchUpdate(
            spreadsheetId=self.SPREADSHEET_ID, body=body).execute()
        print(f"{result.get('totalUpdatedCells')} cells updated.")


# Функция для записи данных о смене в Google Sheets
def start_shift(user_id):
    if user_id not in user_data:
        print("User not found")
        bot.send_message(user_id, "Ошибка: данные пользователя не найдены. Начните с /start.")
        return

    gs = GoogleSheet()
    current_time = datetime.now().strftime("%d/%m, %H:%M:%S")
    user = user_data[user_id]

    try:
        result = gs.service.spreadsheets().values().get(
            spreadsheetId=gs.SPREADSHEET_ID,
            range='График смены!A:E'
        ).execute()

        values = result.get('values', [])
        new_row = len(values) + 1
        range_name = f'График смены!A{new_row}:E{new_row}'

        gs.update_range_values(range_name, [[
            user['latitude'],
            user['longitude'],
            user['user_name'],
            user['status'],
            current_time
        ]])
    except HttpError as error:
        print(f"Google Sheets error: {error}")


# Инициализация бота
bot = telebot.TeleBot(TELEBOT)
user_data = {}

# Загрузка мест работы из файла
if os.path.exists("places.pickle"):
    with open("places.pickle", "rb") as f:
        places = pickle.load(f)
else:
    places = {}  # Словарь для хранения мест работы: {"Название": (широта, долгота)}


# Сохранение мест работы в файл
def save_places():
    with open("places.pickle", "wb") as f:
        pickle.dump(places, f)


# Функция для создания клавиатуры
def create_keyboard(buttons):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    for btn in buttons:
        if isinstance(btn, list):
            markup.row(*[types.KeyboardButton(b) for b in btn])
        else:
            markup.row(types.KeyboardButton(btn))
    return markup


# Функция для удаления предыдущего сообщения
def delete_previous_message(message):
    try:
        bot.delete_message(message.chat.id, message.message_id - 1)
    except Exception as e:
        print(f"Error deleting message: {e}")


# Обработчик команды /start
@bot.message_handler(commands=['start'])
def start(message):
    user_data.pop(message.chat.id, None)  # Сброс данных пользователя
    markup = create_keyboard(['Начать работу'])
    bot.send_message(message.chat.id, f"Привет, {message.from_user.first_name}!", reply_markup=markup)


# Обработчик команды /add_place
@bot.message_handler(commands=['add_place'])
def add_place(message):
    bot.send_message(message.chat.id, "Введите название места работы и его координаты в формате:\n"
                                      "Название, широта, долгота\n"
                                      "Пример: Офис, 55.12345, 37.12345\n"
                                      "https://yandex.ru/maps/213/moscow/\n\n")
    bot.register_next_step_handler(message, process_add_place)


# Обработчик добавления места работы
def process_add_place(message):
    try:
        # Разделяем строку на название и координаты
        parts = message.text.strip().rsplit(',', maxsplit=2)  # Разделяем по последней запятой
        if len(parts) != 3:
            raise ValueError("Неверный формат. Введите: Название, широта, долгота")

        name = parts[0].strip()  # Название может содержать пробелы
        lat = float(parts[1].strip())  # Широта
        lon = float(parts[2].strip())  # Долгота

        places[name] = (lat, lon)
        save_places()
        bot.send_message(message.chat.id, f"Место работы '{name}' добавлено!")
    except ValueError as e:
        bot.send_message(message.chat.id, f"Ошибка: {e}")


# Обработчик команды /remove_place
@bot.message_handler(commands=['remove_place'])
def remove_place(message):
    if not places:
        bot.send_message(message.chat.id, "Список мест работы пуст.")
        return
    markup = create_keyboard(list(places.keys()))
    bot.send_message(message.chat.id, "Выберите место работы для удаления:", reply_markup=markup)
    bot.register_next_step_handler(message, process_remove_place)


# Обработчик удаления места работы
def process_remove_place(message):
    name = message.text
    if name in places:
        del places[name]
        save_places()
        markup = create_keyboard(list(places.keys()))
        bot.send_message(message.chat.id, f"Место работы '{name}' удалено!", reply_markup=markup)
    else:
        bot.send_message(message.chat.id, "Место работы не найдено.")


# Обработчик выбора места работы
@bot.message_handler(func=lambda m: m.text == 'Начать работу')
def choose_place(message):
    if not places:
        bot.send_message(message.chat.id, "Список мест работы пуст. Добавьте места через меню.")
        return

    markup = create_keyboard(list(places.keys()))
    bot.send_message(message.chat.id, "Выберите место работы:", reply_markup=markup)
    bot.register_next_step_handler(message, process_choose_place)


# Обработчик выбора места работы
def process_choose_place(message):
    name = message.text
    if name in places:
        lat, lon = places[name]
        user_data[message.chat.id] = {
            'latitude': lat,
            'longitude': lon,
            'logpass': False,
            'user_name': message.from_user.first_name,
            'status': "Начало смены"
        }

        # Создаем кнопку с запросом геолокации
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
        btn = types.KeyboardButton('Отправить свою геолокацию', request_location=True)
        markup.add(btn)

        bot.send_message(message.chat.id,
                         f"Место работы установлено: {name}\nОтправьте свою геолокацию",
                         reply_markup=markup)
    else:
        bot.send_message(message.chat.id, "Место работы не найдено.")


# Обработчик геолокации
@bot.message_handler(content_types=['location'])
def handle_location(message):
    user_id = message.chat.id

    # Проверяем, есть ли пользователь в системе
    if user_id not in user_data:
        bot.send_message(user_id, "Сначала выберите место работы через меню")
        return start(message)

    user = user_data[user_id]
    current_loc = message.location
    threshold = 0.01  # Порог для определения "на месте" (~1.1 км)

    # Удаляем предыдущее сообщение с геолокацией
    delete_previous_message(message)

    # Проверяем, совпадает ли местоположение
    if (abs(user['latitude'] - current_loc.latitude) > threshold or
            abs(user['longitude'] - current_loc.longitude) > threshold):
        markup = create_keyboard(['/start'])
        bot.send_message(user_id, "Вы не на рабочем месте!", reply_markup=markup)
        return

    # Обрабатываем статус смены
    if user['logpass']:
        # Завершение смены
        user['status'] = "Конец смены"
        start_shift(user_id)
        markup = create_keyboard(['/start'])
        bot.send_message(user_id, "✅ Смена завершена", reply_markup=markup)
        user_data.pop(user_id, None)  # Очищаем данные
    else:
        # Начало смены
        user['logpass'] = True
        start_shift(user_id)

        # Создаем клавиатуру с кнопкой для завершения смены
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
        end_shift_button = types.KeyboardButton('Закончить смену', request_location=True)
        markup.add(end_shift_button)

        bot.send_message(user_id, "✅ Смена начата!\nДля завершения отправьте геолокацию снова",
                         reply_markup=markup)


# Обработчик неизвестных сообщений
@bot.message_handler(func=lambda m: True, content_types=['text'])
def handle_unknown(message):
    if not message.text.startswith('/'):
        bot.send_message(message.chat.id, "Используйте кнопки меню для взаимодействия")


# Запуск бота
if __name__ == '__main__':
    bot.polling(none_stop=True)
