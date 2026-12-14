"""Indirim botu v0.1: butonlu menu + Hepsiburada resmi kampanyalari."""
import asyncio
import html
import logging
import os
import re
import time
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
ALLOWED_CHAT_ID = os.getenv("ALLOWED_CHAT_ID")  # opsiyonel: sadece sen kullan
CACHE_SECONDS = int(os.getenv("CACHE_SECONDS", "900"))
PAGE_SIZE = 8

HB_URL = "https://www.hepsiburada.com/kampanyalar"
HB_HOST = "hepsiburada.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)  # istekler token'i loga yazmasin
log = logging.getLogger("indirimbot")

_cache = {}  # anahtar -> (zaman, liste)


# ------------------------------------------------------------ kampanya okuma
def parse_campaigns(html_text, base_url, host_suffix=HB_HOST):
    """Sayfadaki /kampanyalar/<slug> baglantilarini (baslik, url) listesine cevirir."""
    soup = BeautifulSoup(html_text, "html.parser")
    seen, items = set(), []
    for a in soup.find_all("a", href=True):
        parts = urlsplit(urljoin(base_url, a["href"]))
        if not parts.netloc.endswith(host_suffix):
            continue
        path = parts.path
        if "/kampanyalar/" not in path or path.rstrip("/") == "/kampanyalar":
            continue
        url = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
        if url in seen:
            continue
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        if len(title) < 5:  # resim baglantisi vb.; metinli olani sonra gelebilir
            continue
        seen.add(url)
        items.append({"title": title[:140], "url": url})
    return items


class FetchError(Exception):
    """Okuma hatasi; HTTP durum kodunu mesaja koyar (ornek: HTTP 403)."""


def fetch_hb():
    last = None
    for attempt in range(2):
        if attempt:
            time.sleep(3)
        try:
            with requests.Session() as sess:
                sess.headers.update(HEADERS)
                r = sess.get(HB_URL, timeout=25)
        except requests.RequestException as e:
            last = FetchError(type(e).__name__)
            log.warning("Hepsiburada baglanti hatasi (deneme %d): %s", attempt + 1, e)
            continue
        if r.status_code == 200:
            return parse_campaigns(r.text, HB_URL)
        server = r.headers.get("Server", "?")
        log.warning(
            "Hepsiburada HTTP %s (deneme %d), Server=%s, govde=%d bayt",
            r.status_code, attempt + 1, server, len(r.content),
        )
        last = FetchError(f"HTTP {r.status_code}")
    raise last


def get_hb(refresh=False):
    """(zaman, liste, bayat_mi). Okuma basarisizsa eski liste varsa onu doner."""
    now = time.time()
    hit = _cache.get("hb")
    if hit and not refresh and now - hit[0] < CACHE_SECONDS:
        return hit[0], hit[1], False
    try:
        items = fetch_hb()
    except FetchError:
        if hit:
            return hit[0], hit[1], True
        raise
    _cache["hb"] = (now, items)
    return now, items, False


# --------------------------------------------------------------- arayuz
MENU_TEXT = (
    "Merhaba! Ben indirim avcisiyim.\n"
    "Bir magaza sec, guncel resmi kampanyalari gostereyim."
)


def menu_markup():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🛒 Hepsiburada kampanyaları", callback_data="hb:0")],
            [InlineKeyboardButton("🛍 Trendyol (yakında)", callback_data="soon:Trendyol")],
            [InlineKeyboardButton("📦 Amazon (yakında)", callback_data="soon:Amazon")],
        ]
    )


def render_hb_page(items, ts, page, stale=False):
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(page, 0), pages - 1)
    chunk = items[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
    ago = max(0, int((time.time() - ts) // 60))
    lines = [f"<b>Hepsiburada kampanyaları</b> ({page + 1}/{pages})", ""]
    for i, it in enumerate(chunk, start=page * PAGE_SIZE + 1):
        lines.append(
            f'{i}. <a href="{html.escape(it["url"], quote=True)}">'
            f'{html.escape(it["title"])}</a>'
        )
    lines += ["", f"<i>{ago} dk önce güncellendi</i>"]
    if stale:
        lines.append("<i>⚠ Hepsiburada şu an engelliyor, son kayıtlı liste gösteriliyor.</i>")

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀ Önceki", callback_data=f"hb:{page - 1}"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("Sonraki ▶", callback_data=f"hb:{page + 1}"))
    rows = [nav] if nav else []
    rows.append(
        [
            InlineKeyboardButton("🔄 Yenile", callback_data=f"hbr:{page}"),
            InlineKeyboardButton("🏠 Menü", callback_data="menu"),
        ]
    )
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def allowed(update: Update):
    if not ALLOWED_CHAT_ID:
        return True
    chat = update.effective_chat
    return chat is not None and str(chat.id) == ALLOWED_CHAT_ID


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    await update.message.reply_text(MENU_TEXT, reply_markup=menu_markup())


async def safe_edit(q, text, markup, html_mode=False):
    try:
        await q.edit_message_text(
            text,
            reply_markup=markup,
            parse_mode=ParseMode.HTML if html_mode else None,
            disable_web_page_preview=True,
        )
    except BadRequest as e:
        if "not modified" not in str(e).lower():
            raise


async def show_hb(q, page, refresh):
    try:
        ts, items, stale = await asyncio.to_thread(get_hb, refresh)
    except Exception as e:
        log.warning("Hepsiburada okunamadi: %s", e)
        await safe_edit(
            q,
            f"Hepsiburada kampanyalarını okuyamadım ({e or type(e).__name__}).\n"
            "Site geçici olarak engelliyor olabilir, biraz sonra tekrar dene.",
            InlineKeyboardMarkup(
                [
                    [InlineKeyboardButton("🔄 Tekrar dene", callback_data="hbr:0")],
                    [InlineKeyboardButton("🏠 Menü", callback_data="menu")],
                ]
            ),
        )
        return
    if not items:
        log.warning("Hepsiburada sayfasinda kampanya baglantisi bulunamadi")
        await safe_edit(
            q,
            "Kampanya bulamadım. Sayfa yapısı değişmiş olabilir.",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 Menü", callback_data="menu")]]
            ),
        )
        return
    text, markup = render_hb_page(items, ts, page, stale)
    await safe_edit(q, text, markup, html_mode=True)


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not allowed(update):
        return
    data = q.data or ""
    if data == "menu":
        await safe_edit(q, MENU_TEXT, menu_markup())
    elif data.startswith("soon:"):
        store = data.split(":", 1)[1]
        await safe_edit(
            q,
            f"{store} kampanyaları yakında. Önce Hepsiburada'yı sağlamlaştırıyoruz.",
            InlineKeyboardMarkup(
                [[InlineKeyboardButton("🏠 Menü", callback_data="menu")]]
            ),
        )
    elif data.startswith(("hb:", "hbr:")):
        kind, _, num = data.partition(":")
        page = int(num) if num.isdigit() else 0
        await show_hb(q, page, refresh=(kind == "hbr"))


def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CallbackQueryHandler(on_button))
    log.info("Bot basladi")
    app.run_polling()


if __name__ == "__main__":
    main()
