import os
import sqlite3
from flask import Flask, render_template, request, jsonify, send_file
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

app = Flask(__name__)

# Инициализация базы данных SQLite 
DATABASE = 'database.db'

def init_db():
    """Создает таблицы для хранения истории диалога и данных пользователя, если их нет."""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    # Таблица для логов сообщений 
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender TEXT,
            message TEXT
        )
    ''')
    # Таблица для текущего состояния сессии заполнения резюме 
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_session (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')
    conn.commit()
    conn.close()

# Запускаем создание БД при импорте/запуске
init_db()

# Переменная для отслеживания текущего шага в диалоге 
# Шаги: 'idle', 'waiting_name', 'waiting_phone', 'waiting_email', 'waiting_education', 'waiting_experience', 'waiting_skills'
def get_session_step():
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM user_session WHERE key='step'")
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else 'idle'

def set_session_step(step_value):
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("INSERT OR REPLACE INTO user_session (key, value) VALUES ('step', ?)", (step_value,))
    conn.commit()
    conn.close()

def save_chat_log(sender, message):
    """Сохраняет реплики в историю сообщений[cite: 44]."""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()
    cursor.execute("INSERT INTO chat_history (sender, message) VALUES (?, ?)", (sender, message))
    conn.commit()
    conn.close()


# СЛОВАРЬ ШАБЛОННЫХ ОТВЕТОВ (Статические команды бота - 10-15 типовых запросов) 
FAQ_RESPONSES = {
    "привет": "Привет! Готов помочь составить резюме. Напиши 'начать' для пошагового заполнения.",
    "здравствуйте": "Здравствуйте! Я чат-бот Конструктор Резюме. Чтобы начать, напишите команду 'начать'.",
    "пока": "До свидания! Удачи в поиске работы и составлении резюме!",
    "спасибо": "Всегда рад помочь! Обращайтесь.",
    "команды": "Доступные команды: привет, начать, команды, статус, очистить, автор, подсказка, pdf, навыки, контакты, образование, опыт.",
    "автор": "Проект разработал студент университета IITU в рамках дисциплины 'Программирование на Python'.",
    "статус": "Я работаю в штатном режиме. База данных SQLite подключена успешно!",
    "подсказка": "Хорошее резюме должно быть лаконичным, содержать релевантный опыт и не превышать 1-2 страниц.",
    "pdf": "Чтобы скачать PDF, заполните форму справа и нажмите зеленую кнопку 'Скачать резюме в PDF'.",
    "навыки": "В поле навыков лучше писать стек технологий через запятую. Например: Python, SQL, Git, Django.",
    "контакты": "Указывайте актуальный телефон и email, чтобы рекрутер смог оперативно с вами связаться.",
    "образование": "Укажите ваш ВУЗ, факультет, специальность и год выпуска. Это важно для молодых специалистов.",
    "опыт": "Описывайте опыт в обратном хронологическом порядке: сначала последнее место работы, затем предыдущие."
}


@app.route('/')
def index():
    """Отображение главной страницы проекта."""
    return render_template('index.html')


@app.route('/chat', methods=['POST'])  # Использован POST для AJAX-обработки 
def chat():
    """Логика обработки сообщений чат-бота[cite: 5, 21, 55]."""
    data = request.get_json()
    
    # Обработка ошибки: пустой запрос 
    if not data or 'message' not in data:
        return jsonify({"response": "Ошибка: Пустой ввод.", "field": None, "value": None})
    
    user_text = data['message'].strip()
    user_text_lower = user_text.lower()
    
    # Сохраняем входящее сообщение пользователя в базу данных 
    save_chat_log("User", user_text)
    
    current_step = get_session_step()
    
    #  ЛОГИКА СБРОСА / ОЧИСТКИ 
    if user_text_lower == "очистить":
        set_session_step('idle')
        save_chat_log("Bot", "Состояние сброшено. Можем начать сначала.")
        return jsonify({"response": "Состояние сброшено. Можем начать сначала. Заполните поля заново.", "field": None, "value": None})

    #РЕЖИМ ОЖИДАНИЯ СТАРТА / ПОШАГОВЫЙ ДИАЛОГ 
    if user_text_lower == "начать" and current_step == 'idle':
        set_session_step('waiting_name')
        reply = "Отлично! Давайте создадим резюме. Шаг 1: Введите ваше ФИО полностью."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": None, "value": None})
        
    # Шаг 1: Получили имя -> просим телефон
    if current_step == 'waiting_name':
        set_session_step('waiting_phone')
        reply = f"Принято, {user_text}! Шаг 2: Введите ваш номер телефона."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "name", "value": user_text})
        
    # Шаг 2: Получили телефон -> просим email
    if current_step == 'waiting_phone':
        set_session_step('waiting_email')
        reply = "Спасибо! Шаг 3: Введите ваш адрес электронной почты (Email)."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "phone", "value": user_text})
        
    # Шаг 3: Получили email -> просим образование 
    if current_step == 'waiting_email':
        # Простая валидация некорректного ввода email 
        if "@" not in user_text:
            reply = "Кажется, email введен неверно (отсутствует символ @). Попробуйте еще раз:"
            save_chat_log("Bot", reply)
            return jsonify({"response": reply, "field": None, "value": None})
        set_session_step('waiting_education')
        reply = "Записал. Шаг 4: Расскажите о вашем образовании (ВУЗ, специальность, год окончания)."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "email", "value": user_text})
        
    # Шаг 4: Получили образование -> просим опыт работы 
    if current_step == 'waiting_education':
        set_session_step('waiting_experience')
        reply = "Понял. Шаг 5: Опишите ваш опыт работы (Место работы, должность, ключевые задачи)."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "education", "value": user_text})
        
    # Шаг 5: Получили опыт -> просим ключевые навыки 
    if current_step == 'waiting_experience':
        set_session_step('waiting_skills')
        reply = "Замечательно. И последний шаг 6: Перечислите ваши ключевые навыки (через запятую)."
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "experience", "value": user_text})
        
    # Шаг 6: Получили навыки -> Завершаем опрос 
    if current_step == 'waiting_skills':
        set_session_step('idle') # Возвращаем в обычный режим
        reply = "Ура! Все данные успешно собраны и перенесены в форму справа. Теперь вы можете нажать кнопку 'Скачать резюме в PDF'!"
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": "skills", "value": user_text})


    # ЕСЛИ МЫ НЕ В РЕЖИМЕ ПОШАГОВОГО ОПРОСА — ИЩЕМ ОТВЕТ В СЛОВАРЕ (FAQ) 
    if user_text_lower in FAQ_RESPONSES:
        reply = FAQ_RESPONSES[user_text_lower]
        save_chat_log("Bot", reply)
        return jsonify({"response": reply, "field": None, "value": None})
        
    # Корректная реакция на неизвестные команды
    reply = "К сожалению, я не понял эту команду. Напишите 'команды', чтобы увидеть список доступных фраз, или 'начать' для сборки резюме."
    save_chat_log("Bot", reply)
    return jsonify({"response": reply, "field": None, "value": None})


@app.route('/generate_pdf', methods=['POST'])
def generate_pdf():
    """Принимает данные из веб-формы (POST) и генерирует PDF-файл резюме[cite: 5, 55]."""
    # Сбор данных из HTML-формы 
    name = request.form.get('name', 'Не указано')
    phone = request.form.get('phone', 'Не указано')
    email = request.form.get('email', 'Не указано')
    education = request.form.get('education', 'Не указано')
    experience = request.form.get('experience', 'Не указано')
    skills = request.form.get('skills', 'Не указано')
    
    pdf_filename = "resume.pdf"
    
    # Создаем PDF документ формата Letter
    c = canvas.Canvas(pdf_filename, pagesize=letter)
    
    # ВАЖНО ДЛЯ ЗАЩИТЫ: Для поддержки кириллицы (русского языка) подключаем стандартный шрифт Arial.
    # Он гарантированно есть на большинстве Windows систем. Если запускаешь на MacOS/Linux, убедись, что шрифт по этому пути доступен, 
    # либо положи файл шрифта arial.ttf рядом с app.py.
    font_path = "C:\\Windows\\Fonts\\arial.txt" # Для тестов на Windows часто меняют расширение на .ttf
    # Безопасный студенческий вариант — использовать стандартные шрифты Reportlab (но они поддерживают только латиницу по умолчанию).
    # Для демонстрации на русском регистрируем шрифт:
    try:
        pdfmetrics.registerFont(TTFont('Arial', 'arial.ttf'))
        font_name = 'Arial'
    except:
        # Если шрифта нет, используем Helvetica (но русский текст может отображаться некорректно — предупреди препода!) 
        font_name = 'Helvetica'
        
    # Отрисовка элементов PDF-документа
    c.setFont(font_name, 22)
    c.drawString(50, 730, "РЕЗЮМЕ")
    c.setStrokeColorRGB(0, 0.46, 1) # Синяя разделительная полоса
    c.setLineWidth(2)
    c.line(50, 715, 550, 715)
    
    # Личные данные
    c.setFont(font_name, 14)
    c.drawString(50, 680, f"ФИО: {name}")
    c.drawString(50, 655, f"Телефон: {phone}")
    c.drawString(50, 630, f"Email: {email}")
    
    # Раздел Образование
    c.setFont(font_name, 16)
    c.drawString(50, 580, "Образование:")
    c.line(50, 570, 200, 570)
    c.setFont(font_name, 12)
    # Разбиваем текст по строкам, если он длинный
    y = 550
    for line in education.split('\n'):
        c.drawString(50, y, line)
        y -= 20
        
    # Раздел Опыт работы
    y -= 10
    c.setFont(font_name, 16)
    c.drawString(50, y, "Опыт работы:")
    c.line(50, y-10, 200, y-10)
    c.setFont(font_name, 12)
    y -= 30
    for line in experience.split('\n'):
        c.drawString(50, y, line)
        y -= 20
        
    # Раздел Навыки
    y -= 10
    c.setFont(font_name, 16)
    c.drawString(50, y, "Профессиональные навыки:")
    c.line(50, y-10, 200, y-10)
    c.setFont(font_name, 12)
    y -= 30
    c.drawString(50, y, skills)
    
    # Закрываем и сохраняем файл
    c.showPage()
    c.save()
    
    # Отправляем сгенерированный файл пользователю для скачивания
    return send_file(pdf_filename, as_attachment=True)


if __name__ == '__main__':
    # Запуск локального сервера разработки 
    app.run(debug=True, port=5000)