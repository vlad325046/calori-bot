# 🍎 Calori Bot

Telegram-бот для трекинга калорий. Анализирует описание еды через LLM и сохраняет КБЖУ в SQLite.

## Возможности

- Отправь описание еды текстом → получи разбор КБЖУ
- `/stats` — суммарное КБЖУ за сегодня
- `/history` — последние 10 записей

## Установка

```bash
# Создай виртуальное окружение
python -m venv .venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # Linux/macOS

# Установи зависимости
pip install -r requirements.txt
```

## Настройка

Заполни файл `.env`:

```
BOT_TOKEN=токен_от_@BotFather
OPENROUTER_API_KEY=ключ_от_openrouter.ai
```

- **BOT_TOKEN** — получи у [@BotFather](https://t.me/BotFather) в Telegram
- **OPENROUTER_API_KEY** — зарегистрируйся на [openrouter.ai](https://openrouter.ai) и создай API-ключ

## Запуск

```bash
python bot.py
```

## Стек

- Python 3.11+
- [aiogram 3](https://docs.aiogram.dev/) — Telegram Bot API
- [aiohttp](https://docs.aiohttp.org/) — HTTP-запросы к OpenRouter
- SQLite — локальное хранилище данных
- OpenRouter API (модель: StepFun Step 3.5 Flash)
