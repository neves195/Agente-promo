"""Fonte Shopee: lê o feed de produtos do programa de afiliados (CSV grande, atualizado todo dia).

O link do feed contém o seu identificador de afiliado: fica só na variável de ambiente
SHOPEE_FEED_URL (ou no Secret do GitHub), nunca em arquivos do projeto.
"""
import csv
import sys
import tempfile
from pathlib import Path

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


def _say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def parse(fh, category_of, opts: dict | None = None, progress=None):
    """Itera Offers de um CSV do feed. Só mantém o que for GPU/SSD (por título), novo e de loja bem avaliada."""
    opts = opts or {}
    min_rating = float(opts.get("min_shop_rating", 0))
    official = bool(opts.get("official", False))
    use_affiliate = bool(opts.get("use_affiliate_links", False))
    for n, row in enumerate(csv.DictReader(fh), 1):
        if progress and n % 200_000 == 0:
            progress(f"[shopee] {n:,} produtos lidos...".replace(",", "."))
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


def fetch(url: str, category_of, opts: dict | None = None, progress=_say):
    """Baixa o feed (≈190 MB) para um arquivo temporário, mostrando o progresso, e depois lê em streaming."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "feed.csv"
        with requests.get(url, stream=True, timeout=(20, 180), headers=HEADERS) as r:
            r.raise_for_status()
            compressed = bool(r.headers.get("Content-Encoding"))
            total = 0 if compressed else int(r.headers.get("Content-Length") or 0)
            done = last = 0
            progress("[shopee] baixando o feed...")
            with open(path, "wb") as f:
                for chunk in r.iter_content(1 << 20):          # já descompacta gzip sozinho
                    f.write(chunk)
                    done += len(chunk)
                    if done - last >= 25 << 20:
                        last = done
                        progress(f"[shopee] baixados {done >> 20} MB" + (f" de {total >> 20} MB" if total else ""))
        progress(f"[shopee] download concluído ({done >> 20} MB). Lendo os produtos...")
        with open(path, encoding="utf-8-sig", newline="") as fh:
            yield from parse(fh, category_of, opts, progress)
        progress("[shopee] leitura concluída.")
