"""Fonte Shopee: lê o feed de produtos do programa de afiliados (CSV grande, atualizado todo dia).

O link do feed contém o seu identificador de afiliado: fica só na variável de ambiente
SHOPEE_FEED_URL (ou no Secret do GitHub), nunca em arquivos do projeto.
"""
import csv
import io

import requests

from ..models import Offer

csv.field_size_limit(50_000_000)          # as descrições dos produtos são longas
HEADERS = {"User-Agent": "Mozilla/5.0 (promo-agent)"}
NEW = {"new", "novo", "nova"}


def _num(value) -> float | None:
    v = str(value or "").strip()
    if not v:
        return None
    if "," in v and "." not in v:
        v = v.replace(",", ".")
    try:
        return float(v)
    except ValueError:
        return None


def parse(fh, category_of, opts: dict | None = None):
    """Itera Offers de um CSV do feed. Só mantém o que for GPU/SSD (por título), novo e de loja bem avaliada."""
    opts = opts or {}
    min_rating = float(opts.get("min_shop_rating", 0))
    official = bool(opts.get("official", False))
    use_affiliate = bool(opts.get("use_affiliate_links", False))
    for row in csv.DictReader(fh):
        title = row.get("title") or ""
        cat = category_of(title)
        if not cat:
            continue
        if (row.get("condition") or "new").strip().lower() not in NEW:
            continue
        price = _num(row.get("sale_price")) or _num(row.get("price"))
        rating = _num(row.get("shop_rating"))
        if not price or (rating is not None and rating < min_rating):
            continue
        link = (use_affiliate and row.get("product_short link")) or row.get("product_link") or ""
        if not link:
            continue
        cb = (row.get("cb_option") or "").strip().lower()
        yield Offer(
            source="Shopee", title=title.strip(), price=price, url=link, category=cat,
            official_store=official,
            international=bool(cb) and not cb.startswith("non"),
            extra={"shop": row.get("shop_name"), "shop_rating": rating,
                   "discount_percentage": _num(row.get("discount_percentage")),
                   "list_price": _num(row.get("price"))},
        )


def fetch(url: str, category_of, opts: dict | None = None):
    """Baixa o feed em streaming (≈190 MB) sem carregar tudo na memória."""
    with requests.get(url, stream=True, timeout=(20, 180), headers=HEADERS) as r:
        r.raise_for_status()
        r.raw.decode_content = True
        yield from parse(io.TextIOWrapper(r.raw, encoding="utf-8-sig", newline=""), category_of, opts)
