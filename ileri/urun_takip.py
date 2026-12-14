import asyncio
import json
import logging
import os
import random
import re
import sqlite3
from datetime import datetime

import requests
from bs4 import BeautifulSoup
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

BOT_TOKEN = os.environ["BOT_TOKEN"]
ALLOWED_CHAT_ID = os.getenv("ALLOWED_CHAT_ID")  # opsiyonel: sadece sen kullan
CHECK_MINUTES = int(os.getenv("CHECK_MINUTES", "60"))
MIN_DROP_PERCENT = float(os.getenv("MIN_DROP_PERCENT", "5"))
DB_PATH = os.getenv("DB_PATH", "prices.db")

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
}

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO
)
log = logging.getLogger("indirimbot")


# ---------------------------------------------------------------- veritabani
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                title TEXT,
                target_price REAL,
                last_price REAL,
                currency TEXT,
                fail_count INTEGER DEFAULT 0,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                price REAL NOT NULL,
                ts TEXT NOT NULL
            );
            """
        )


# ------------------------------------------------------------ fiyat cikarma
def parse_price(value):
    """'1.299,90', '1299.90', 1299.9, '₺1.299' -> float"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = re.sub(r"[^\d.,]", "", str(value))
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.299,90
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,299.90
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # 1.299 -> binlik
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _from_jsonld(soup):
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for node in _walk(data):
            t = node.get("@type")
            types = t if isinstance(t, list) else [t]
            if "Product" not in types:
                continue
            offers = node.get("offers")
            for off in offers if isinstance(offers, list) else [offers]:
                if not isinstance(off, dict):
                    continue
                price = parse_price(
                    off.get("price") or off.get("lowPrice")
                )
                if price:
                    return node.get("name"), price, off.get("priceCurrency")
    return None


def _from_meta(soup):
    keys = [
        ("property", "product:price:amount"),
        ("property", "og:price:amount"),
        ("itemprop", "price"),
        ("name", "twitter:data1"),
    ]
    for attr, key in keys:
        el = soup.find(attrs={attr: key})
        if el:
            price = parse_price(el.get("content") or el.get_text())
            if price:
                cur = soup.find(attrs={attr: key.replace("amount", "currency")})
                return None, price, cur.get("content") if cur else None
    return None


def fetch_product(url):
    """(baslik, fiyat, para birimi) dondurur, bulamazsa hata firlatir."""
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    found = _from_jsonld(soup) or _from_meta(soup)
    if not found:
        raise ValueError("Sayfada fiyat bulunamadi")
    title, price, currency = found

    if not title:
        og = soup.find("meta", property="og:title")
        title = (og.get("content") if og else None) or (
            soup.title.get_text(strip=True) if soup.title else url
        )
    return title.strip()[:150], price, currency or "TRY"


def fmt(price, currency="TRY"):
    sym = "₺" if currency in ("TRY", "TL", None) else f" {currency}"
    txt = f"{price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{txt}{sym}"


# --------------------------------------------------------------- komutlar
def allowed(update: Update):
    if not ALLOWED_CHAT_ID:
        return True
    return str(update.effective_chat.id) == ALLOWED_CHAT_ID


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await update.message.reply_text(
        "Merhaba! Ben indirim avcisiyim.\n\n"
        "/ekle <link> [hedef fiyat] - urun takibe al\n"
        "/liste - takip ettiklerin\n"
        "/gecmis <id> - fiyat gecmisi\n"
        "/sil <id> - takipten cikar\n\n"
        "Hedef fiyat yazmazsan %"
        f"{MIN_DROP_PERCENT:g} ve ustu dususlerde haber veririm.\n"
        f"Kontrol sikligi: {CHECK_MINUTES} dk"
    )


async def ekle(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if not ctx.args:
        await update.message.reply_text("Kullanim: /ekle <link> [hedef fiyat]")
        return
    url = ctx.args[0]
    target = parse_price(ctx.args[1]) if len(ctx.args) > 1 else None
    msg = await update.message.reply_text("Bakiyorum...")
    try:
        title, price, cur = await asyncio.to_thread(fetch_product, url)
    except Exception as e:
        await msg.edit_text(
            f"Fiyati okuyamadim ({e}). Site bot engeli koyuyor olabilir."
        )
        return
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        cur_ = c.execute(
            "INSERT INTO products (chat_id,url,title,target_price,last_price,"
            "currency,created_at) VALUES (?,?,?,?,?,?,?)",
            (update.effective_chat.id, url, title, target, price, cur, now),
        )
        pid = cur_.lastrowid
        c.execute(
            "INSERT INTO history (product_id,price,ts) VALUES (?,?,?)",
            (pid, price, now),
        )
    extra = f"\nHedef: {fmt(target, cur)}" if target else ""
    await msg.edit_text(
        f"Takibe aldim (#{pid})\n{title}\nSimdiki fiyat: {fmt(price, cur)}{extra}"
    )


async def liste(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    with db() as c:
        rows = c.execute(
            "SELECT * FROM products WHERE chat_id=?",
            (update.effective_chat.id,),
        ).fetchall()
    if not rows:
        await update.message.reply_text("Takip listen bos. /ekle ile baslayabilirsin.")
        return
    lines = []
    for r in rows:
        t = f" (hedef {fmt(r['target_price'], r['currency'])})" if r["target_price"] else ""
        lines.append(f"#{r['id']} {r['title'][:60]}\n   {fmt(r['last_price'], r['currency'])}{t}")
    await update.message.reply_text("\n\n".join(lines))


async def gecmis(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Kullanim: /gecmis <id>")
        return
    pid = int(ctx.args[0])
    with db() as c:
        p = c.execute(
            "SELECT * FROM products WHERE id=? AND chat_id=?",
            (pid, update.effective_chat.id),
        ).fetchone()
        if not p:
            await update.message.reply_text("Boyle bir urun yok.")
            return
        h = c.execute(
            "SELECT price, ts FROM history WHERE product_id=? ORDER BY id DESC LIMIT 10",
            (pid,),
        ).fetchall()
        lo, hi = c.execute(
            "SELECT MIN(price), MAX(price) FROM history WHERE product_id=?", (pid,)
        ).fetchone()
    rows = "\n".join(f"{x['ts'][:16]}  {fmt(x['price'], p['currency'])}" for x in h)
    await update.message.reply_text(
        f"{p['title'][:80]}\nEn dusuk: {fmt(lo, p['currency'])} | En yuksek: {fmt(hi, p['currency'])}\n\n{rows}"
    )


async def sil(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    if not ctx.args or not ctx.args[0].isdigit():
        await update.message.reply_text("Kullanim: /sil <id>")
        return
    pid = int(ctx.args[0])
    with db() as c:
        n = c.execute(
            "DELETE FROM products WHERE id=? AND chat_id=?",
            (pid, update.effective_chat.id),
        ).rowcount
        c.execute("DELETE FROM history WHERE product_id NOT IN (SELECT id FROM products)")
    await update.message.reply_text("Silindi." if n else "Boyle bir urun yok.")


# --------------------------------------------------------- periyodik kontrol
async def check_all(ctx: ContextTypes.DEFAULT_TYPE):
    with db() as c:
        products = c.execute("SELECT * FROM products").fetchall()
    log.info("%d urun kontrol ediliyor", len(products))

    for p in products:
        await asyncio.sleep(random.uniform(2, 6))  # nazik ol
        try:
            _, price, cur = await asyncio.to_thread(fetch_product, p["url"])
        except Exception as e:
            fails = (p["fail_count"] or 0) + 1
            with db() as c:
                c.execute("UPDATE products SET fail_count=? WHERE id=?", (fails, p["id"]))
            log.warning("#%s okunamadi: %s", p["id"], e)
            if fails == 5:
                await ctx.bot.send_message(
                    p["chat_id"],
                    f"#{p['id']} {p['title'][:60]} 5 kez ust uste okunamadi. "
                    "Link degismis veya site engelliyor olabilir.",
                )
            continue

        old = p["last_price"]
        now = datetime.now().isoformat(timespec="seconds")
        with db() as c:
            c.execute("INSERT INTO history (product_id,price,ts) VALUES (?,?,?)", (p["id"], price, now))
            c.execute(
                "UPDATE products SET last_price=?, currency=?, fail_count=0 WHERE id=?",
                (price, cur, p["id"]),
            )
            lo = c.execute(
                "SELECT MIN(price) FROM history WHERE product_id=? AND id < (SELECT MAX(id) FROM history WHERE product_id=?)",
                (p["id"], p["id"]),
            ).fetchone()[0]

        if not old or price >= old:
            continue

        drop = (old - price) / old * 100
        target = p["target_price"]
        hit_target = target is not None and price <= target < old
        big_drop = target is None and drop >= MIN_DROP_PERCENT
        if not (hit_target or big_drop):
            continue

        lines = [
            "INDIRIM!" if not hit_target else "HEDEF FIYATA INDI!",
            p["title"][:100],
            f"{fmt(old, cur)} -> {fmt(price, cur)} (%{drop:.0f})",
        ]
        if lo is not None and price <= lo:
            lines.append("Takip ettigim en dusuk fiyat bu.")
        lines.append(p["url"])
        await ctx.bot.send_message(p["chat_id"], "\n".join(lines))


# --------------------------------------------------------------------- main
def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ekle", ekle))
    app.add_handler(CommandHandler("liste", liste))
    app.add_handler(CommandHandler("gecmis", gecmis))
    app.add_handler(CommandHandler("sil", sil))
    app.job_queue.run_repeating(check_all, interval=CHECK_MINUTES * 60, first=60)
    log.info("Bot basladi")
    app.run_polling()


if __name__ == "__main__":
    main()
