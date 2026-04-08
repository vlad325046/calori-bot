"""Telegram-бот для трекинга калорий с анализом КБЖУ через LLM."""

import asyncio
import json
import logging
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from typing import Optional

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import Message
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "google/gemini-2.5-flash-lite"

# Промпт для LLM: возвращает строго JSON-массив с КБЖУ
SYSTEM_PROMPT = """Ты — нутрициолог-аналитик. Пользователь описывает еду, которую он съел.
Верни JSON-массив, где каждый элемент — отдельный продукт/блюдо.

Формат ответа (ТОЛЬКО валидный JSON, без markdown, без комментариев):
[
  {"product": "название", "calories": число, "protein": число, "fat": число, "carbs": число}
]

Значения calories — в ккал, protein/fat/carbs — в граммах. Округляй до целых.
Если не можешь определить продукт, верни пустой массив []."""

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


# ── БД ────────────────────────────────────────────────────────────────────────

DB_PATH = os.getenv("DB_PATH", "calories.db")


def init_db():
    """Создаёт таблицы при первом запуске."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                product TEXT NOT NULL,
                calories INTEGER NOT NULL,
                protein REAL NOT NULL,
                fat REAL NOT NULL,
                carbs REAL NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS goals (
                user_id INTEGER PRIMARY KEY,
                calories INTEGER NOT NULL
            )
        """)


def save_meal(user_id: int, product: str, cal: int, prot: float, fat: float, carbs: float):
    """Сохраняет одну запись о приёме пищи."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO meals (user_id, product, calories, protein, fat, carbs) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, product, cal, prot, fat, carbs),
        )


def get_today_stats(user_id: int) -> dict:
    """Возвращает суммарное КБЖУ за сегодня (UTC)."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            """SELECT COALESCE(SUM(calories),0), COALESCE(SUM(protein),0),
                      COALESCE(SUM(fat),0), COALESCE(SUM(carbs),0), COUNT(*)
               FROM meals WHERE user_id = ? AND date(created_at) = ?""",
            (user_id, today),
        ).fetchone()
    return {"calories": row[0], "protein": row[1], "fat": row[2], "carbs": row[3], "count": row[4]}


def get_history(user_id: int, limit: int = 10) -> list[dict]:
    """Возвращает последние N записей пользователя."""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """SELECT product, calories, protein, fat, carbs, created_at
               FROM meals WHERE user_id = ? ORDER BY id DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
    return [
        {"product": r[0], "calories": r[1], "protein": r[2], "fat": r[3], "carbs": r[4], "time": r[5]}
        for r in rows
    ]


def save_goal(user_id: int, calories: int):
    """Устанавливает дневную цель калорий для пользователя."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO goals (user_id, calories) VALUES (?, ?)",
            (user_id, calories),
        )


def get_goal(user_id: int) -> Optional[int]:
    """Возвращает дневную цель калорий или None."""
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT calories FROM goals WHERE user_id = ?", (user_id,)
        ).fetchone()
    return row[0] if row else None


# ── OpenRouter API ────────────────────────────────────────────────────────────

async def analyze_food(text: str) -> list[dict]:
    """Отправляет описание еды в LLM и возвращает список продуктов с КБЖУ."""
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": MODEL,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "temperature": 0.1,
    }

    # Retry с экспоненциальной задержкой при 429 (rate limit)
    max_retries = 3
    base_delay = 5  # секунд

    async with aiohttp.ClientSession() as session:
        for attempt in range(max_retries + 1):
            async with session.post(OPENROUTER_URL, headers=headers, json=payload, allow_redirects=False) as resp:
                if resp.status == 429:
                    if attempt < max_retries:
                        delay = base_delay * (2 ** attempt)
                        log.warning("Rate limit (429), retry %d/%d через %dс", attempt + 1, max_retries, delay)
                        await asyncio.sleep(delay)
                        continue
                    raise RuntimeError("Лимит запросов OpenRouter. Попробуй позже.")

                if resp.status != 200:
                    body = await resp.text()
                    log.error("OpenRouter error %s: %s", resp.status, body)
                    raise RuntimeError(f"OpenRouter API вернул {resp.status}")

                data = await resp.json()
                break

    content = data["choices"][0]["message"]["content"]
    parsed = json.loads(content)

    # LLM может вернуть массив напрямую или обернуть в объект
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        # Ищем первый ключ, содержащий список
        for value in parsed.values():
            if isinstance(value, list):
                return value
    return []


# ── Хэндлеры ─────────────────────────────────────────────────────────────────

@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "👋 Привет! Я бот для трекинга калорий.\n\n"
        "🍽 Просто напиши, что ты съел, и я рассчитаю КБЖУ.\n"
        "📊 /stats — статистика за сегодня\n"
        "📋 /history — последние 10 записей\n"
        "🎯 /goal — установить дневную цель калорий"
    )


@dp.message(Command("goal"))
async def cmd_goal(message: Message):
    """Показывает или устанавливает дневную цель: /goal или /goal 2000"""
    parts = message.text.split()

    # /goal без аргументов — показать текущую цель
    if len(parts) < 2:
        goal = get_goal(message.from_user.id)
        if goal:
            await message.answer(f"🎯 Текущая цель: <b>{goal}</b> ккал/день\n\nЧтобы изменить: /goal 2000", parse_mode="HTML")
        else:
            await message.answer("🎯 Цель не установлена.\n\nУстанови: /goal 2000")
        return

    if not parts[1].isdigit():
        await message.answer("🎯 Укажи цель в ккал, например: /goal 2000")
        return

    target = int(parts[1])
    if target < 500 or target > 10000:
        await message.answer("⚠️ Укажи реалистичную цель (500–10000 ккал).")
        return

    save_goal(message.from_user.id, target)
    await message.answer(f"✅ Дневная цель установлена: <b>{target}</b> ккал", parse_mode="HTML")


@dp.message(Command("stats"))
async def cmd_stats(message: Message):
    s = get_today_stats(message.from_user.id)
    if s["count"] == 0:
        await message.answer("📭 Сегодня ещё нет записей. Напиши, что ты съел!")
        return

    lines = [
        f"📊 <b>Статистика за сегодня</b>\n",
        f"🔥 Калории: <b>{s['calories']}</b> ккал",
        f"🥩 Белки: <b>{s['protein']:.1f}</b> г",
        f"🧈 Жиры: <b>{s['fat']:.1f}</b> г",
        f"🍞 Углеводы: <b>{s['carbs']:.1f}</b> г",
        f"\n🍽 Приёмов пищи: {s['count']}",
    ]

    # Прогресс к дневной цели
    goal = get_goal(message.from_user.id)
    if goal:
        pct = min(s['calories'] / goal * 100, 100)
        filled = round(pct / 10)
        bar = "▓" * filled + "░" * (10 - filled)
        status = "✅" if pct >= 100 else "🔄"
        lines.append(f"\n🎯 Цель: {s['calories']} / {goal} ккал ({pct:.0f}%)")
        lines.append(f"{status} [{bar}]")

    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("history"))
async def cmd_history(message: Message):
    records = get_history(message.from_user.id)
    if not records:
        await message.answer("📭 Записей пока нет. Напиши, что ты съел!")
        return

    lines = ["📋 <b>Последние записи</b>\n"]
    for i, r in enumerate(records, 1):
        # Показываем только время (HH:MM) из datetime-строки
        time_str = r["time"][11:16] if len(r["time"]) >= 16 else r["time"]
        lines.append(
            f"{i}. <b>{r['product']}</b>\n"
            f"   🔥 {r['calories']} ккал | 🥩 {r['protein']}г | 🧈 {r['fat']}г | 🍞 {r['carbs']}г\n"
            f"   🕐 {time_str}"
        )

    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(F.text)
async def handle_food(message: Message):
    """Обрабатывает текстовое описание еды."""
    wait_msg = await message.answer("🔍 Анализирую...")

    try:
        items = await analyze_food(message.text)
    except Exception as exc:
        log.exception("Ошибка при анализе еды")
        await wait_msg.edit_text(f"❌ Ошибка анализа: {exc}")
        return

    if not items:
        await wait_msg.edit_text("🤔 Не удалось распознать продукты. Попробуй описать подробнее.")
        return

    # Сохраняем каждый продукт и формируем ответ
    lines = ["✅ <b>Записано!</b>\n"]
    total_cal = total_prot = total_fat = total_carbs = 0

    for item in items:
        product = item.get("product", "—")
        cal = int(item.get("calories", 0))
        prot = float(item.get("protein", 0))
        fat = float(item.get("fat", 0))
        carbs = float(item.get("carbs", 0))

        save_meal(message.from_user.id, product, cal, prot, fat, carbs)
        total_cal += cal
        total_prot += prot
        total_fat += fat
        total_carbs += carbs

        lines.append(
            f"🍽 <b>{product}</b>\n"
            f"   🔥 {cal} ккал | 🥩 {prot}г | 🧈 {fat}г | 🍞 {carbs}г"
        )

    # Итого — показываем только если продуктов больше одного
    if len(items) > 1:
        lines.append(
            f"\n📊 <b>Итого:</b> 🔥 {total_cal} ккал | "
            f"🥩 {total_prot:.1f}г | 🧈 {total_fat:.1f}г | 🍞 {total_carbs:.1f}г"
        )

    await wait_msg.edit_text("\n".join(lines), parse_mode="HTML")

    # Уведомление при достижении дневной цели
    goal = get_goal(message.from_user.id)
    if goal:
        today = get_today_stats(message.from_user.id)
        if today["calories"] >= goal:
            await message.answer("🎉 <b>Поздравляю!</b> Ты достиг дневной цели по калориям! 🎯", parse_mode="HTML")


# ── Запуск ────────────────────────────────────────────────────────────────────

async def main():
    init_db()
    log.info("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
