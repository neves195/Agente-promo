"""Fonte Shopee: lê o feed de produtos do programa de afiliados (CSV grande, atualizado todo dia).

O link do feed contém o seu identificador de afiliado: fica só na variável de ambiente
SHOPEE_FEED_URL (ou no Secret do GitHub), nunca em arquivos do projeto.
"""
import csv
import re
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

import requests

from .. import filters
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
    pix = float(opts.get("pix_discount_percent", 0))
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
        list_price = price
        if pix:                               # o feed não traz o preço Pix/cupom: estima pelo desconto típico
            price = round(price * (1 - pix / 100), 2)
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
                   "list_price": _num(row.get("price")), "pix_estimate": bool(pix),
                   "feed_price": list_price},
        )


@contextmanager
def download(url: str, progress=_say):
    """Baixa o feed (≈190 MB) para um arquivo temporário, mostrando o progresso. Devolve o caminho."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "feed.csv"
        with requests.get(url, stream=True, timeout=(20, 180), headers=HEADERS) as r:
            r.raise_for_status()
            stamp = r.headers.get("Last-Modified") or r.headers.get("ETag")
            if stamp:                              # mostra se o feed mudou desde a última rodada
                progress(f"[shopee] versão do feed: {stamp}")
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
        yield path


def fetch(url: str, category_of, opts: dict | None = None, progress=_say):
    with download(url, progress) as path, open(path, encoding="utf-8-sig", newline="") as fh:
        yield from parse(fh, category_of, opts, progress)
    progress("[shopee] leitura concluída.")


GPU_HINT = re.compile(r"\b(placa de v[ií]deo|geforce|radeon|rtx|rx|gtx)\b")
SSD_HINT = re.compile(r"\b(ssd|nvme|m 2)\b")     # palavras inteiras: "rocam 2005" não é "m 2"


def diagnose(fh, gpu_cfg: dict, ssd_cfg: dict, opts: dict | None = None):
    """Mostra POR QUE os produtos parecidos com GPU/SSD foram aprovados ou recusados.

    Devolve (total de linhas, contagem por (tipo, motivo), exemplos por (tipo, motivo)).
    """
    opts = opts or {}
    min_rating = float(opts.get("min_shop_rating", 0))
    stats, samples, total = Counter(), defaultdict(list), 0
    for row in csv.DictReader(fh):
        total += 1
        title = row.get("title") or ""
        t = filters.norm(title)
        kind = "gpu" if GPU_HINT.search(t) else "ssd" if SSD_HINT.search(t) else None
        if not kind:
            continue
        cfg = gpu_cfg if kind == "gpu" else ssd_cfg
        _, reason = (filters.explain_gpu if kind == "gpu" else filters.explain_ssd)(title, cfg)
        price = _num(row.get("sale_price")) or _num(row.get("price"))
        rating = _num(row.get("shop_rating"))
        if not reason:
            if (row.get("condition") or "new").strip().lower() not in NEW:
                reason = "produto usado"
            elif rating is not None and rating < min_rating:
                reason = f"loja com nota abaixo de {min_rating}"
            elif not price:
                reason = "sem preço"
            elif not (cfg["min_price"] <= price <= cfg["max_price"]):
                reason = f"preço fora da faixa (R$ {cfg['min_price']:.0f} a {cfg['max_price']:.0f})"
            else:
                reason = "APROVADO"
        key = (kind, reason)
        stats[key] += 1
        if len(samples[key]) < 3:
            samples[key].append(f"R$ {price or 0:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                                + f" – {title.strip()[:80]}")
    return total, stats, samples
