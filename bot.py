"""
Telegram test bot (aiogram 3)

Pastki menyu  : 5 ta fan tugmasi. Bosilganda shu fandan random 50 ta savol.
Test paytida  : ⏸ Pauza / ▶️ Davom ettirish va ⛔ Testni tugatish.
Yon menyu     : /start va /admin.
Har savolga 45 soniya. Variantlar har safar aralashadi.
Xato javobda to'g'ri javob ko'rsatiladi. Xabarlar himoyalangan (protect_content).
"""

import asyncio
import html
import json
import logging
import os
import random
import time

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

# ================= SOZLAMALAR =================
# Render -> Environment Variables:
#   BOT_TOKEN  = BotFather bergan token
#   ADMIN_IDS  = admin Telegram ID lari, vergul bilan (masalan: 123456789,987654321)
def _load_env_file():
    """Kompyuterda ishlatish uchun: .env fayl bo'lsa o'qiydi (Render'da kerak emas)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.isdigit()}

QUESTION_COUNT = 50   # har testda nechta savol
TIME_LIMIT = 45       # har savolga soniya
LETTERS = "ABCD"
BASE = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE, "data.json")

# (tugma matni, savollar fayli)
SUBJECTS = [
    ("📘 Dars boshqaruvi", "dars_boshqaruvi.json"),
    ("📗 Ona tili va rus tili", "ona_tili_va_rus_tili.json"),
    ("📙 Reading and writing", "Reading_and_writing.json"),
    ("📕 Speaking", "speaking.json"),
    ("📒 Til aspektlari", "Til_aspektlari.json"),
]

BTN_PAUSE = "⏸ Pauza"
BTN_RESUME = "▶️ Davom ettirish"
BTN_STOP = "⛔ Testni tugatish"

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("testbot")


# ================= SAVOLLAR =================
def load_subject(fname: str) -> list[dict]:
    with open(os.path.join(BASE, "savollar", fname), encoding="utf-8") as f:
        items = json.load(f)
    out = []
    for it in items:
        if len(it["variantlar"]) == 4 and 0 <= int(it["javob"]) < 4:
            out.append({"question": it["savol"], "options": it["variantlar"], "correct": int(it["javob"])})
    return out


BANK: list[list[dict]] = []
for _title, _file in SUBJECTS:
    BANK.append(load_subject(_file))
    log.info("%s: %d ta savol", _title, len(BANK[-1]))


def build_test(subj: int, seed: int) -> list[dict]:
    """seed bir xil bo'lsa test ham bir xil chiqadi (bot qayta ishga tushsa ham)."""
    rng = random.Random(seed)
    pool = BANK[subj]
    picked = rng.sample(pool, min(QUESTION_COUNT, len(pool)))
    prepared, prev_pos = [], None
    for q in picked:
        correct_text = q["options"][q["correct"]]
        others = [o for i, o in enumerate(q["options"]) if i != q["correct"]]
        rng.shuffle(others)
        pos = rng.choice([p for p in range(4) if p != prev_pos])  # ketma-ket bir xil harf bo'lmasin
        others.insert(pos, correct_text)
        prepared.append({"question": q["question"], "options": others, "correct": pos})
        prev_pos = pos
    return prepared


_cache: dict[tuple, list] = {}


def get_test(subj: int, seed: int) -> list[dict]:
    key = (subj, seed)
    if key not in _cache:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = build_test(subj, seed)
    return _cache[key]


# ================= STATISTIKA (admin uchun) =================
def load_data() -> dict:
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"users": {}, "results": [], "started": 0}


DATA = load_data()


def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(DATA, f, ensure_ascii=False)
    except Exception as e:
        log.warning("data saqlanmadi: %s", e)


def remember_user(u):
    uid = str(u.id)
    if uid not in DATA["users"]:
        DATA["users"][uid] = {"name": u.full_name, "username": u.username or ""}
        save_data()


def add_result(chat_id: int, subj: int, score: int, total: int, finished: bool):
    u = DATA["users"].get(str(chat_id), {})
    DATA["results"].append({
        "id": chat_id, "name": u.get("name", "?"), "subj": subj,
        "score": score, "total": total, "done": finished, "t": int(time.time()),
    })
    DATA["results"] = DATA["results"][-1000:]
    save_data()


# ================= KLAVIATURALAR =================
def main_kb() -> ReplyKeyboardMarkup:
    t = [s[0] for s in SUBJECTS]
    rows = [[KeyboardButton(text=t[0])], [KeyboardButton(text=t[1])],
            [KeyboardButton(text=t[2]), KeyboardButton(text=t[3])], [KeyboardButton(text=t[4])]]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def test_kb(paused: bool = False) -> ReplyKeyboardMarkup:
    first = BTN_RESUME if paused else BTN_PAUSE
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=first), KeyboardButton(text=BTN_STOP)]], resize_keyboard=True
    )


def answer_kb(subj: int, seed: int, index: int, score: int) -> InlineKeyboardMarkup:
    # Test holati tugmaning ichida: a:<fan>:<seed>:<savol>:<ball>:<tanlov>
    row = [
        InlineKeyboardButton(text=L, callback_data=f"a:{subj}:{seed}:{index}:{score}:{i}")
        for i, L in enumerate(LETTERS)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def question_text(subj: int, test: list, index: int, seconds: int | None = TIME_LIMIT) -> str:
    q = test[index]
    opts = "\n".join(f"<b>{LETTERS[i]})</b> {html.escape(o)}" for i, o in enumerate(q["options"]))
    head = f"{SUBJECTS[subj][0]}\n📝 <b>Savol {index + 1}/{len(test)}</b>"
    text = f"{head}\n\n{html.escape(q['question'])}\n\n{opts}"
    return text + (f"\n\n⏱ {seconds} soniya" if seconds else "")


bot = Bot(BOT_TOKEN)
dp = Dispatcher()

# chat_id -> joriy test haqida yordamchi ma'lumot
# {subj, seed, index, score, msg_id, timer, deadline, open, paused, stopped}
active: dict[int, dict] = {}
waiting_broadcast: set[int] = set()


# ================= TEST JARAYONI =================
async def close_buttons(chat_id: int, msg_id: int) -> bool:
    """Javob tugmalarini olib tashlaydi. Allaqachon olingan bo'lsa False qaytaradi."""
    try:
        await bot.edit_message_reply_markup(chat_id=chat_id, message_id=msg_id, reply_markup=None)
        return True
    except TelegramBadRequest:
        return False


async def send_question(chat_id: int, subj: int, seed: int, index: int, score: int,
                        seconds: int = TIME_LIMIT):
    test = get_test(subj, seed)
    if index >= len(test):
        await finish_test(chat_id, subj, score, len(test))
        return
    msg = await bot.send_message(
        chat_id, question_text(subj, test, index, seconds), parse_mode="HTML",
        reply_markup=answer_kb(subj, seed, index, score), protect_content=True,
    )
    cur = active.get(chat_id)
    if cur is None or cur["seed"] != seed:
        cur = {"subj": subj, "seed": seed}
        active[chat_id] = cur
    cur.update(index=index, score=score, msg_id=msg.message_id, open=True, paused=False,
               deadline=time.monotonic() + seconds)
    cur["timer"] = asyncio.create_task(
        timeout_watch(chat_id, msg.message_id, subj, seed, index, score, seconds))


async def timeout_watch(chat_id, msg_id, subj, seed, index, score, seconds):
    await asyncio.sleep(seconds)
    await process_answer(chat_id, msg_id, subj, seed, index, score, None)


# Javob berilgan savollar (ikki marta sanalmasligi uchun)
handled: set[int] = set()


def mark_handled(msg_id: int) -> bool:
    """Savolni yopilgan deb belgilaydi. Avval yopilgan bo'lsa False."""
    if msg_id in handled:
        return False
    if len(handled) > 50000:
        handled.clear()
    handled.add(msg_id)
    return True


async def process_answer(chat_id, msg_id, subj, seed, index, score, choice):
    if not mark_handled(msg_id):
        return  # bu savolga allaqachon javob berilgan / vaqt tugagan / pauza
    mine = active.get(chat_id)
    if mine and mine.get("msg_id") == msg_id:
        mine["open"] = False
        if choice is not None and mine.get("timer"):
            mine["timer"].cancel()

    test = get_test(subj, seed)
    q = test[index]
    right = f"<b>{LETTERS[q['correct']]})</b> {html.escape(q['options'][q['correct']])}"
    if choice is None:
        result = f"⌛ <b>Vaqt tugadi!</b>\nTo'g'ri javob: {right}"
    elif choice == q["correct"]:
        score += 1
        result = "✅ <b>To'g'ri!</b>"
    else:
        result = f"❌ <b>Noto'g'ri.</b> Siz: {LETTERS[choice]}\nTo'g'ri javob: {right}"

    if mine:
        mine["index"], mine["score"] = index + 1, score

    async def show_result():
        # matnni o'zgartirish tugmalarni ham olib tashlaydi
        try:
            await bot.edit_message_text(
                question_text(subj, test, index, None) + "\n\n" + result,
                chat_id=chat_id, message_id=msg_id, parse_mode="HTML",
            )
        except TelegramBadRequest as e:
            log.warning("edit xato: %s", e)

    async def next_question():
        now = active.get(chat_id)
        if mine is not None and (mine.get("stopped") or now is not mine or mine.get("paused")):
            return  # to'xtatilgan, yangi test boshlangan yoki pauza
        if now is not None and now["seed"] != seed:
            return
        await send_question(chat_id, subj, seed, index + 1, score)

    # natija va keyingi savol bir vaqtda, kutishsiz
    await asyncio.gather(show_result(), next_question())


async def finish_test(chat_id: int, subj: int, score: int, total: int):
    active.pop(chat_id, None)
    add_result(chat_id, subj, score, total, True)
    pct = round(score * 100 / total) if total else 0
    await bot.send_message(
        chat_id,
        f"🏁 <b>Test tugadi!</b>\n{SUBJECTS[subj][0]}\n\n"
        f"To'g'ri javoblar: <b>{score}/{total}</b> ({pct}%)\n\n"
        f"Yana ishlash uchun pastdagi fanlardan birini tanlang.",
        parse_mode="HTML", reply_markup=main_kb(), protect_content=True,
    )


async def stop_active(chat_id: int) -> dict | None:
    cur = active.pop(chat_id, None)
    if cur:
        cur["stopped"] = True
        if cur.get("timer"):
            cur["timer"].cancel()
        if cur.get("msg_id") and mark_handled(cur["msg_id"]):
            await close_buttons(chat_id, cur["msg_id"])
    return cur


# ================= FOYDALANUVCHI HANDLERLARI =================
@dp.message(CommandStart())
async def cmd_start(m: Message):
    remember_user(m.from_user)
    await stop_active(m.chat.id)
    waiting_broadcast.discard(m.chat.id)
    await m.answer(
        f"Assalomu alaykum, {html.escape(m.from_user.first_name or '')}! 👋\n\n"
        f"Pastdagi menyudan fanni tanlang. Har safar {QUESTION_COUNT} ta savol random tushadi, "
        f"har biriga {TIME_LIMIT} soniya vaqt beriladi.",
        reply_markup=main_kb(), protect_content=True,
    )


@dp.message(F.text.in_({s[0] for s in SUBJECTS}))
async def start_subject(m: Message):
    remember_user(m.from_user)
    subj = [s[0] for s in SUBJECTS].index(m.text)
    if not BANK[subj]:
        await m.answer("Bu fan uchun savollar yuklanmagan.")
        return
    old = await stop_active(m.chat.id)
    if old:
        add_result(m.chat.id, old["subj"], old.get("score", 0), old.get("index", 0), False)
    DATA["started"] = DATA.get("started", 0) + 1
    save_data()
    seed = random.randint(1, 10**9)
    total = min(QUESTION_COUNT, len(BANK[subj]))
    await m.answer(
        f"{SUBJECTS[subj][0]}\nTest boshlandi: {total} ta savol, har biriga {TIME_LIMIT} soniya. Omad! 🍀",
        reply_markup=test_kb(), protect_content=True,
    )
    await send_question(m.chat.id, subj, seed, 0, 0)


@dp.message(F.text == BTN_PAUSE)
async def pause_test(m: Message):
    cur = active.get(m.chat.id)
    if not cur or cur.get("paused"):
        await m.answer("Hozir faol test yo'q.", reply_markup=main_kb() if not cur else test_kb(True))
        return
    cur["paused"] = True
    if cur.get("timer"):
        cur["timer"].cancel()
    cur["resend"] = False
    cur["remaining"] = TIME_LIMIT
    if cur.get("open") and mark_handled(cur["msg_id"]):
        # savol ochiq turgan edi: qolgan vaqtni eslab qolamiz, savolni yashiramiz
        cur["open"] = False
        cur["resend"] = True
        cur["remaining"] = max(5, int(cur["deadline"] - time.monotonic()))
        try:
            await bot.edit_message_text(
                f"⏸ Savol {cur['index'] + 1} pauzada.", chat_id=m.chat.id, message_id=cur["msg_id"])
        except TelegramBadRequest:
            pass
    await m.answer(
        f"⏸ <b>Pauza.</b> Natija hozircha: {cur['score']} ta to'g'ri.\n"
        f"Davom ettirish uchun «{BTN_RESUME}» tugmasini bosing.",
        parse_mode="HTML", reply_markup=test_kb(True), protect_content=True,
    )


@dp.message(F.text == BTN_RESUME)
async def resume_test(m: Message):
    cur = active.get(m.chat.id)
    if not cur or not cur.get("paused"):
        if not cur:
            await m.answer("Test topilmadi. Fanni qaytadan tanlang.", reply_markup=main_kb())
        else:
            await m.answer("Test davom etmoqda.", reply_markup=test_kb())
        return
    cur["paused"] = False
    await m.answer("▶️ Davom etamiz!", reply_markup=test_kb(), protect_content=True)
    seconds = cur["remaining"] if cur.get("resend") else TIME_LIMIT
    await send_question(m.chat.id, cur["subj"], cur["seed"], cur["index"], cur["score"], seconds)


@dp.message(F.text == BTN_STOP)
async def stop_test(m: Message):
    cur = await stop_active(m.chat.id)
    if cur:
        add_result(m.chat.id, cur["subj"], cur.get("score", 0), cur.get("index", 0), False)
        await m.answer(
            f"⛔ Test tugatildi.\nNatija: <b>{cur.get('score', 0)}</b> ta to'g'ri "
            f"({cur.get('index', 0)} ta savoldan).",
            parse_mode="HTML", reply_markup=main_kb(), protect_content=True,
        )
    else:
        await m.answer("Test tugatildi.", reply_markup=main_kb())


@dp.callback_query(F.data.startswith("a:"))
async def on_answer(c: CallbackQuery):
    try:
        _, subj, seed, index, score, choice = c.data.split(":")
        subj, seed, index, score, choice = int(subj), int(seed), int(index), int(score), int(choice)
        assert 0 <= subj < len(SUBJECTS)
    except (ValueError, AssertionError):
        await c.answer("Eski tugma. Fanni qaytadan tanlang.", show_alert=True)
        return
    chat_id = c.message.chat.id
    cur = active.get(chat_id)
    if cur and cur["seed"] != seed:
        await c.answer("Bu eski testdan. Hozirgi savolga javob bering.")
        return
    if cur and cur.get("paused"):
        await c.answer("Test pauzada.")
        return
    await c.answer()
    await process_answer(chat_id, c.message.message_id, subj, seed, index, score, choice)


# ================= ADMIN =================
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Statistika", callback_data="adm:stat")],
        [InlineKeyboardButton(text="🏆 Oxirgi natijalar", callback_data="adm:last")],
        [InlineKeyboardButton(text="📢 Hammaga xabar yuborish", callback_data="adm:bc")],
    ])


@dp.message(Command("admin"))
async def cmd_admin(m: Message):
    if not is_admin(m.from_user.id):
        await m.answer(
            f"⛔ Siz admin emassiz.\nSizning ID: <code>{m.from_user.id}</code>\n"
            f"(Bot egasi shu ID ni Render'dagi ADMIN_IDS ga yozsa, admin bo'lasiz.)",
            parse_mode="HTML",
        )
        return
    await m.answer("👨‍💼 <b>Admin panel</b>", parse_mode="HTML", reply_markup=admin_kb())


@dp.callback_query(F.data.startswith("adm:"))
async def admin_action(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("Ruxsat yo'q", show_alert=True)
        return
    act = c.data.split(":")[1]
    await c.answer()
    if act == "stat":
        res = DATA["results"]
        lines = [
            "📊 <b>Statistika</b>",
            f"👥 Foydalanuvchilar: <b>{len(DATA['users'])}</b>",
            f"▶️ Boshlangan testlar: <b>{DATA.get('started', 0)}</b>",
            f"🏁 Oxirigacha ishlangan: <b>{sum(1 for r in res if r['done'])}</b>",
            f"🟢 Hozir test ishlayotganlar: <b>{len(active)}</b>",
            "",
        ]
        for i, (title, _) in enumerate(SUBJECTS):
            done = [r for r in res if r["subj"] == i and r["done"] and r["total"]]
            avg = round(sum(r["score"] * 100 / r["total"] for r in done) / len(done)) if done else 0
            lines.append(f"{title}: {len(BANK[i])} savol, {len(done)} ta test, o'rtacha {avg}%")
        await c.message.answer("\n".join(lines), parse_mode="HTML")
    elif act == "last":
        res = DATA["results"][-20:][::-1]
        if not res:
            await c.message.answer("Hali natijalar yo'q.")
            return
        rows = []
        for r in res:
            mark = "🏁" if r["done"] else "⛔"
            rows.append(f"{mark} {html.escape(r['name'])} — {SUBJECTS[r['subj']][0]}: "
                        f"{r['score']}/{r['total']}")
        await c.message.answer("🏆 <b>Oxirgi 20 natija</b>\n\n" + "\n".join(rows), parse_mode="HTML")
    elif act == "bc":
        waiting_broadcast.add(c.from_user.id)
        await c.message.answer("📢 Hammaga yuboriladigan xabarni yozing.\nBekor qilish uchun /start bosing.")


@dp.message(F.from_user.id.func(lambda uid: uid in waiting_broadcast))
async def do_broadcast(m: Message):
    waiting_broadcast.discard(m.from_user.id)
    if not is_admin(m.from_user.id):
        return
    ok = fail = 0
    for uid in list(DATA["users"]):
        try:
            await m.copy_to(int(uid))
            ok += 1
        except (TelegramForbiddenError, TelegramBadRequest):
            fail += 1
        await asyncio.sleep(0.05)
    await m.answer(f"📢 Yuborildi: {ok} ta. Yetib bormadi: {fail} ta.")


@dp.message()
async def fallback(m: Message):
    remember_user(m.from_user)
    cur = active.get(m.chat.id)
    if cur:
        await m.answer("Test davom etmoqda: savol tagidagi A, B, C, D tugmalaridan birini bosing.",
                       reply_markup=test_kb(cur.get("paused", False)))
    else:
        await m.answer("Pastdagi menyudan fanni tanlang.", reply_markup=main_kb())


# ================= WEB SERVER (Render + UptimeRobot) =================
async def health(request):
    return web.Response(text="Bot ishlayapti ✅")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Web server %d-portda ishga tushdi", port)


async def main():
    await start_web_server()
    # Yon menyu (Menu tugmasi): start va admin
    await bot.set_my_commands([
        BotCommand(command="start", description="Botni boshlash"),
        BotCommand(command="admin", description="Admin panel"),
    ])
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
