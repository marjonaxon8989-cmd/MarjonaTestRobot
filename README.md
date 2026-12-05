# Telegram test bot

Pastki menyu: 5 ta fan. Har bosilganda shu fandan **random 50 ta savol**, variantlar aralashadi,
har savolga **45 soniya**. Test paytida **⏸ Pauza** va **⛔ Testni tugatish** tugmalari.
Yon menyu (Menu): **/start** va **/admin**.

| Fan | Savollar |
|---|---|
| Dars boshqaruvi | 200 |
| Ona tili va rus tili | 98 |
| Reading and writing | 100 |
| Speaking | 100 |
| Til aspektlari | 199 |

## 1. GitHub
Repository'ga zip ichidagi hamma narsani yuklang: `bot.py`, `requirements.txt`, `render.yaml`,
`README.md`, `.gitignore` va **`savollar` papkasi** (papkani butunligicha sudrab tashlang).

## 2. Render
New + → Web Service → repo.
- Build: `pip install -r requirements.txt`
- Start: `python bot.py`
- Instance: Free
- Environment Variables:
  - `BOT_TOKEN` = BotFather tokeni
  - `ADMIN_IDS` = sizning Telegram ID (bir nechta bo'lsa vergul bilan). ID ni bilish uchun botga /admin yozing.

## 3. UptimeRobot
HTTP(s) monitor → `https://<bot-nomi>.onrender.com/health` → 5 daqiqa.

## Admin panel (/admin)
📊 Statistika, 🏆 Oxirgi natijalar, 📢 Hammaga xabar yuborish.
Eslatma: Render bepul tarifida bot qayta deploy bo'lganda statistika (data.json) nolga tushadi.

## Savollarni o'zgartirish
`savollar/<fan>.json`:
`{"savol": "...", "variantlar": ["..", "..", "..", ".."], "javob": 0}` — javob: 0=1-variant ... 3=4-variant.
