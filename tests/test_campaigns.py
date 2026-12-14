import os
import sys

os.environ.setdefault("BOT_TOKEN", "test-token")
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import bot  # noqa: E402

BASE = "https://www.hepsiburada.com/kampanyalar"

SAMPLE = """
<html><body>
  <a href="/kampanyalar">Tüm kampanyalar</a>
  <a href="/kampanyalar/secili-lenovo-laptoplarda-sepette-10-indirim?trackingId=1">
     <img src="x.png">
  </a>
  <a href="/kampanyalar/secili-lenovo-laptoplarda-sepette-10-indirim?trackingId=1">
     Seçili Lenovo Laptoplarda Sepette %10 net indirim
  </a>
  <a href="https://www.hepsiburada.com/kampanyalar/beyaz-esyalarda-sepette-10">
     Beyaz eşyalarda   sepette %10
  </a>
  <a href="https://baska-site.com/kampanyalar/zararli">Başka site kampanyası</a>
  <a href="/elektronik">Elektronik</a>
</body></html>
"""


def test_parse_campaigns():
    items = bot.parse_campaigns(SAMPLE, BASE)
    urls = [i["url"] for i in items]
    assert urls == [
        "https://www.hepsiburada.com/kampanyalar/secili-lenovo-laptoplarda-sepette-10-indirim",
        "https://www.hepsiburada.com/kampanyalar/beyaz-esyalarda-sepette-10",
    ]
    assert items[0]["title"].startswith("Seçili Lenovo")
    assert items[1]["title"] == "Beyaz eşyalarda sepette %10"


def test_render_pages():
    items = [{"title": f"Kampanya {i}", "url": f"https://x.com/kampanyalar/{i}"} for i in range(20)]
    text, markup = bot.render_hb_page(items, __import__("time").time(), 0)
    assert "(1/3)" in text and "Kampanya 0" in text
    labels = [b.text for row in markup.inline_keyboard for b in row]
    assert "Sonraki ▶" in labels and "◀ Önceki" not in labels
    text, markup = bot.render_hb_page(items, __import__("time").time(), 2)
    labels = [b.text for row in markup.inline_keyboard for b in row]
    assert "◀ Önceki" in labels and "Sonraki ▶" not in labels


def test_html_is_escaped():
    items = [{"title": "<b>kotu</b> & co", "url": 'https://x.com/kampanyalar/a"b'}]
    text, _ = bot.render_hb_page(items, __import__("time").time(), 0)
    assert "<b>kotu</b>" not in text
    assert "&lt;b&gt;kotu&lt;/b&gt; &amp; co" in text
