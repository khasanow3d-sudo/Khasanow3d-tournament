import asyncio
import json
import os
import sqlite3
from aiohttp import web
from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command
from aiogram.types import Message

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}
PORT = int(os.getenv("PORT", "10000"))
TEAMS_FILE = "teams.json"
DB_FILE = "tournament.db"

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN environment variable is missing")

router = Router()


def load_teams():
    with open(TEAMS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def init_db():
    con = sqlite3.connect(DB_FILE)
    con.execute("""CREATE TABLE IF NOT EXISTS results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        grp TEXT NOT NULL,
        home TEXT NOT NULL,
        away TEXT NOT NULL,
        home_score INTEGER NOT NULL,
        away_score INTEGER NOT NULL
    )""")
    con.commit()
    con.close()


def all_teams():
    return load_teams()


def group_teams(group):
    return [t for t in all_teams() if t["group"].upper() == group.upper()]


def find_team(group, name):
    name = name.strip().lower()
    for t in group_teams(group):
        if t["name"].lower() == name:
            return t
    return None


def standings(group):
    teams = {}
    for t in group_teams(group):
        teams[t["name"]] = {"P": 0, "W": 0, "D": 0, "L": 0, "GF": 0, "GA": 0, "Pts": 0, "user": t.get("user", "")}

    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT * FROM results WHERE grp=? ORDER BY id", (group.upper(),)).fetchall()
    con.close()

    for r in rows:
        h, a = r["home"], r["away"]
        hs, a_s = r["home_score"], r["away_score"]
        if h not in teams or a not in teams:
            continue
        teams[h]["P"] += 1
        teams[a]["P"] += 1
        teams[h]["GF"] += hs
        teams[h]["GA"] += a_s
        teams[a]["GF"] += a_s
        teams[a]["GA"] += hs
        if hs > a_s:
            teams[h]["W"] += 1
            teams[a]["L"] += 1
            teams[h]["Pts"] += 3
        elif hs < a_s:
            teams[a]["W"] += 1
            teams[h]["L"] += 1
            teams[a]["Pts"] += 3
        else:
            teams[h]["D"] += 1
            teams[a]["D"] += 1
            teams[h]["Pts"] += 1
            teams[a]["Pts"] += 1

    for v in teams.values():
        v["GD"] = v["GF"] - v["GA"]

    return sorted(teams.items(), key=lambda x: (-x[1]["Pts"], -x[1]["GD"], -x[1]["GF"], x[0]))


def table_text(group):
    rows = standings(group)
    text = f"🏆 <b>Khasanow3d tournaments — {group}-GURUH</b>\n\n"
    text += "<pre>№ Jamoa             O G‘ D M  GF-GA  T\n"
    text += "──────────────────────────────────────\n"
    for i, (name, v) in enumerate(rows, 1):
        short = name[:16]
        text += f"{i:<2} {short:<16} {v['P']:<2} {v['W']:<2} {v['D']:<2} {v['L']:<2} {v['GF']}-{v['GA']:<4} {v['Pts']:<2}\n"
    text += "</pre>"
    return text


def groups_text():
    text = "⚽ <b>KHASANOW3D TOURNAMENTS</b>\n\n"
    for group in "ABCD":
        text += f"<b>{group}-GURUH</b>\n"
        for t in group_teams(group):
            user = f" — {t['user']}" if t.get("user") else ""
            text += f"• {t['name']}{user}\n"
        text += "\n"
    return text


def results_text(group=None):
    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    if group:
        rows = con.execute("SELECT * FROM results WHERE grp=? ORDER BY id", (group.upper(),)).fetchall()
    else:
        rows = con.execute("SELECT * FROM results ORDER BY grp,id").fetchall()
    con.close()
    if not rows:
        return "📋 Hozircha natijalar kiritilmagan."
    text = "📋 <b>O‘YIN NATIJALARI</b>\n"
    last = None
    for r in rows:
        if r["grp"] != last:
            text += f"\n<b>{r['grp']}-guruh</b>\n"
            last = r["grp"]
        text += f"⚽ {r['home']} <b>{r['home_score']} : {r['away_score']}</b> {r['away']}\n"
    return text


@router.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "⚽ <b>KHASANOW3D TOURNAMENTS</b>\n\n"
        "Telegram turnir boshqaruv botiga xush kelibsiz!\n\n"
        "/groups — guruhlar va userlar\n"
        "/jadval — A-D guruhlar jadvali\n"
        "/A /B /C /D — alohida guruh jadvali\n"
        "/natijalar — barcha o‘yinlar\n"
        "/help — yordam",
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer(
        "📌 <b>Buyruqlar</b>\n\n"
        "/groups — guruhlar\n"
        "/jadval — turnir jadvallari\n"
        "/natijalar — natijalar\n\n"
        "👑 <b>Admin natija qo‘shish:</b>\n"
        "/add A | Italiya | Angliya | 5 | 4\n\n"
        "👑 <b>Admin oxirgi natijani o‘chirish:</b>\n"
        "/delete",
        parse_mode="HTML",
    )


@router.message(Command("groups"))
async def groups_cmd(message: Message):
    await message.answer(groups_text(), parse_mode="HTML")


@router.message(Command("jadval"))
async def tables_cmd(message: Message):
    for group in "ABCD":
        await message.answer(table_text(group), parse_mode="HTML")


@router.message(Command("natijalar"))
async def results_cmd(message: Message):
    await message.answer(results_text(), parse_mode="HTML")


@router.message(F.text.regexp(r"^/[ABCD]$"))
async def one_group(message: Message):
    await message.answer(table_text(message.text[1].upper()), parse_mode="HTML")


@router.message(Command("add"))
async def add_result(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Bu buyruq faqat admin uchun.")
        return

    raw = message.text.partition(" ")[2]
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) != 5:
        await message.answer("Format:\n/add A | Italiya | Angliya | 5 | 4")
        return

    group, home, away, hs, a_s = parts
    group = group.upper()
    if group not in "ABCD":
        await message.answer("Guruh faqat A, B, C yoki D bo‘lishi kerak.")
        return
    try:
        hs, a_s = int(hs), int(a_s)
        if hs < 0 or a_s < 0:
            raise ValueError
    except ValueError:
        await message.answer("Hisob 0 yoki undan katta butun son bo‘lishi kerak.")
        return

    h = find_team(group, home)
    a = find_team(group, away)
    if not h or not a:
        await message.answer(f"❌ {group}-guruhdagi jamoa nomini /groups orqali tekshiring.")
        return
    if h["name"].lower() == a["name"].lower():
        await message.answer("Jamoa o‘ziga qarshi o‘ynay olmaydi.")
        return

    con = sqlite3.connect(DB_FILE)
    con.execute("INSERT INTO results(grp,home,away,home_score,away_score) VALUES(?,?,?,?,?)", (group, h["name"], a["name"], hs, a_s))
    con.commit()
    con.close()
    await message.answer(f"✅ Natija qo‘shildi:\n{h['name']} {hs}:{a_s} {a['name']}\n\n{table_text(group)}", parse_mode="HTML")


@router.message(Command("delete"))
async def delete_result(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Bu buyruq faqat admin uchun.")
        return
    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM results ORDER BY id DESC LIMIT 1").fetchone()
    if not row:
        con.close()
        await message.answer("Natijalar bo‘sh.")
        return
    con.execute("DELETE FROM results WHERE id=?", (row["id"],))
    con.commit()
    con.close()
    await message.answer(f"🗑 O‘chirildi: {row['home']} {row['home_score']}:{row['away_score']} {row['away']}")


async def health(request):
    return web.Response(text="KHASANOW3D TOURNAMENTS BOT OK")


async def main():
    init_db()
    bot = Bot(BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
