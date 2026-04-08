# 🍎 Calori Bot

Telegram-бот для трекинга калорий. Анализирует описание еды через LLM и сохраняет КБЖУ в SQLite.

## Возможности

- Отправь описание еды текстом → получи разбор КБЖУ
- `/stats` — суммарное КБЖУ за сегодня + прогресс к цели
- `/history` — последние 10 записей
- `/goal 2000` — установить дневную цель калорий

## Локальная установка

```bash
# Создай виртуальное окружение
python -m venv .venv
.venv\Scripts\activate   # Windows
# source .venv/bin/activate  # Linux/macOS

# Установи зависимости
pip install -r requirements.txt
```

### Настройка

Заполни файл `.env`:

```
BOT_TOKEN=токен_от_@BotFather
OPENROUTER_API_KEY=ключ_от_openrouter.ai
```

- **BOT_TOKEN** — получи у [@BotFather](https://t.me/BotFather) в Telegram
- **OPENROUTER_API_KEY** — зарегистрируйся на [openrouter.ai](https://openrouter.ai) и создай API-ключ

### Запуск

```bash
python bot.py
```

---

## Деплой на сервер (Docker)

### 1. Установка Docker на Ubuntu

```bash
# Обновить пакеты
sudo apt update && sudo apt upgrade -y

# Установить Docker
curl -fsSL https://get.docker.com | sudo sh

# Добавить себя в группу docker (не нужен sudo)
sudo usermod -aG docker $USER
newgrp docker

# Проверить
docker --version
```

### 2. Клонировать проект

```bash
git clone https://github.com/ТВОЙ_ЮЗЕРНЕЙМ/calori-bot.git
cd calori-bot
```

### 3. Создать .env на сервере

```bash
nano .env
```

Вписать:
```
BOT_TOKEN=твой_токен
OPENROUTER_API_KEY=твой_ключ
```

### 4. Запустить одной командой

```bash
docker compose up -d --build
```

Готово! Бот запущен в фоне и автоматически перезапускается при падении.

### Полезные команды

```bash
docker compose logs -f      # Логи в реальном времени
docker compose restart      # Перезапустить
docker compose down         # Остановить
docker compose up -d --build  # Пересобрать и запустить
```

---

## Стек

- Python 3.11+
- [aiogram 3](https://docs.aiogram.dev/) — Telegram Bot API
- [aiohttp](https://docs.aiohttp.org/) — HTTP-запросы к OpenRouter
- SQLite — локальное хранилище данных
- Docker — деплой
- OpenRouter API (модель: Gemini 2.5 Flash Lite)
