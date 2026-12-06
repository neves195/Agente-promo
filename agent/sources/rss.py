"""Fonte de feeds RSS/Atom de comunidades de promoção. O preço vem do título (ou da descrição)."""
import html
import re
import xml.etree.ElementTree as ET

import requests

from ..models import Offer

HEADERS = {"User-Agent": "Mozilla/5.0 (promo-agent)"}
PRICE = re.compile(r"R\$\s?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?")
ALT_LINK = re.compile(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*>', re.I)
HREF = re.compile(r'href=["\']([^"\']+)["\']', re.I)


def extract_price(text: str) -> float | None:
    text = html.unescape(text or "")
    # "de R$ 600 por R$ 379" -> o preço que vale é o depois de "por"
    m = re.search(r"\bpor\s+" + PRICE.pattern, text, re.I) or PRICE.search(text)
    if not m:
        return None
    return float(m.group(1).replace(".", "") + "." + (m.group(2) or "00"))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def entries(xml_text: str):
    """Itera (título, link, descrição) de um feed RSS 2.0 ou Atom."""
    root = ET.fromstring(xml_text)
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry"):
            continue
        f = {_local(c.tag): c for c in el}
        title = (f["title"].text or "").strip() if "title" in f else ""
        link = ""
        if "link" in f:
            link = f["link"].get("href") or (f["link"].text or "").strip()
        desc = ""
        for k in ("description", "summary", "content"):
            if k in f and f[k].text:
                desc = f[k].text
                break
        yield title, link, desc


def parse(xml_text: str, category_of, source: str = "Feed"):
    for title, link, desc in entries(xml_text):
        cat = category_of(title)
        price = extract_price(title) or extract_price(desc)
        if cat and price and link:
            yield Offer(source=source, title=title, price=price, url=link, category=cat)


def fetch(feeds: list[dict], category_of):
    for feed in feeds:
        r = requests.get(feed["url"], timeout=20, headers=HEADERS)
        r.raise_for_status()
        yield from parse(r.text, category_of, feed.get("name", "Feed"))


def discover(page_url: str) -> list[str]:
    """Acha feeds anunciados na página (<link rel=alternate type=application/rss+xml>)."""
    from urllib.parse import urljoin
    r = requests.get(page_url, timeout=20, headers=HEADERS)
    r.raise_for_status()
    found = []
    for tag in ALT_LINK.findall(r.text):
        m = HREF.search(tag)
        if m:
            found.append(urljoin(page_url, html.unescape(m.group(1))))
    return found


def check(feeds: list[dict], category_of) -> None:
    """Diagnóstico: diz se cada feed responde e quantas ofertas úteis ele traz."""
    for feed in feeds:
        try:
            r = requests.get(feed["url"], timeout=20, headers=HEADERS)
            r.raise_for_status()
            total = sum(1 for _ in entries(r.text))
            useful = sum(1 for _ in parse(r.text, category_of))
            print(f"OK   {feed.get('name', feed['url'])}: {total} itens, {useful} servem para GPU/SSD")
        except Exception as e:                                  # diagnóstico: mostra qualquer falha
            print(f"FALHA {feed.get('name', feed['url'])}: {e}")
