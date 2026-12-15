"""Uso:
  python -m agent.run --dry-run                 # busca de verdade, só imprime
  python -m agent.run --fixtures tests/fixtures # offline, usa JSONs de exemplo
  python -m agent.run                           # busca e envia o resumo do dia + alertas
  python -m agent.run --alerts-only             # busca e envia só os alertas (uso de hora em hora)
  python -m agent.run --discover https://site-de-promocoes.com.br   # lista feeds RSS da página
  python -m agent.run --check-feeds             # testa os feeds do config.yaml
  python -m agent.run --test-send               # manda uma mensagem de teste pelo canal do profile.yaml
  python -m agent.run --telegram-chat           # descobre o seu TELEGRAM_CHAT_ID
  python -m agent.run --diagnose-shopee         # explica por que os produtos do feed foram aprovados/recusados
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

import yaml

from . import alerts, filters, notify, profile as profile_mod
from .history import History
from .scoring import rank
from .sources import mercadolivre, rss, shopee


def category_of(cfg: dict):
    def inner(title):
        if filters.match_gpu(title, cfg["gpu"]):
            return "gpu"
        if filters.match_ssd(title, cfg["ssd"]):
            return "ssd"
        if cfg.get("psu") and filters.match_psu(title, cfg["psu"]):
            return "psu"
        return "iphone" if cfg.get("iphone") and filters.match_iphone(title, cfg["iphone"]) else None
    return inner


def _safe(name: str, gen):
    """Uma fonte que falha (ex.: 403 do Mercado Livre sem credenciais) não pode derrubar as outras."""
    try:
        yield from gen
    except Exception as e:                                   # fonte externa: qualquer falha vira aviso
        print(f"[aviso] fonte {name} falhou: {e}", file=sys.stderr)


def collect(cfg: dict, fixtures: str | None):
    shopee_opts = cfg["sources"].get("shopee", {})
    if fixtures:
        for cat in ("gpu", "ssd", "psu", "iphone"):
            f = Path(fixtures) / f"ml_{cat}.json"
            if f.exists():
                yield from mercadolivre.parse(json.loads(f.read_text()), cat)
        feed = Path(fixtures) / "feed.xml"
        if feed.exists():
            yield from rss.parse(feed.read_text(), category_of(cfg), "Feed (exemplo)")
        sf = Path(fixtures) / "shopee_feed.csv"
        if sf.exists():
            with open(sf, encoding="utf-8", newline="") as fh:
                yield from shopee.parse(fh, category_of(cfg), shopee_opts)
        return
    src = cfg["sources"]
    if src["mercadolivre"]["enabled"]:
        for cat in ("gpu", "ssd", "psu", "iphone"):
            if cfg.get(cat):
                yield from _safe("Mercado Livre", mercadolivre.fetch(cfg[cat]["queries"], cat, src["mercadolivre"]["limit"]))
    if src["rss"]["enabled"] and src["rss"]["feeds"]:
        yield from _safe("RSS", rss.fetch(src["rss"]["feeds"], category_of(cfg)))
    if shopee_opts.get("enabled"):
        url = os.getenv("SHOPEE_FEED_URL")
        if url:
            yield from _safe("Shopee", shopee.fetch(url, category_of(cfg), shopee_opts))
        else:
            print("[aviso] Shopee ligada, mas a variável SHOPEE_FEED_URL não está definida; pulando", file=sys.stderr)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--profile", default="profile.yaml")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--alerts-only", action="store_true",
                    help="não envia o resumo do dia, só os alertas (para rodar de hora em hora)")
    ap.add_argument("--fixtures")
    ap.add_argument("--discover", metavar="URL")
    ap.add_argument("--check-feeds", action="store_true")
    ap.add_argument("--test-send", "--test-whatsapp", dest="test_send", action="store_true")
    ap.add_argument("--telegram-chat", action="store_true")
    ap.add_argument("--diagnose-shopee", action="store_true")
    args = ap.parse_args(argv)
    if args.telegram_chat:
        chats = notify.telegram_find_chats()
        if not chats:
            print("Nenhum chat encontrado. Abra o seu bot no Telegram, toque em Iniciar (ou mande 'oi') e rode de novo.")
        for chat_id, name in chats.items():
            print(f"TELEGRAM_CHAT_ID = {chat_id}   ({name})")
        return
    if args.test_send:
        cfg = profile_mod.build(yaml.safe_load(Path(args.config).read_text()),
                                yaml.safe_load(Path(args.profile).read_text()))
        notify.send("✅ PC Deal Agent: o envio de mensagens está funcionando!", cfg)
        print("Mensagem de teste enviada. Confira o seu celular.")
        return
    if args.diagnose_shopee:
        url = os.getenv("SHOPEE_FEED_URL") or sys.exit("Falta a variável SHOPEE_FEED_URL (veja o README).")
        cfg = profile_mod.build(yaml.safe_load(Path(args.config).read_text()),
                                yaml.safe_load(Path(args.profile).read_text()))
        with shopee.download(url) as path, open(path, encoding="utf-8-sig", newline="") as fh:
            total, stats, samples = shopee.diagnose(fh, cfg["gpu"], cfg["ssd"], cfg["sources"].get("shopee"))
        print(f"\nProdutos no feed: {total:,}".replace(",", "."))
        for kind, label in (("gpu", "PLACAS DE VÍDEO"), ("ssd", "SSD")):
            rows = sorted(((n, r) for (k, r), n in stats.items() if k == kind),
                          key=lambda x: (x[1] != "APROVADO", -x[0]))
            print(f"\n== {label}: {sum(n for n, _ in rows)} produtos parecidos ==")
            for n, reason in rows:
                print(f"{n:5d}  {reason}")
                for ex in samples[(kind, reason)]:
                    print(f"         {ex}")
        return
    if args.discover:
        print("\n".join(rss.discover(args.discover)) or "Nenhum feed anunciado nessa página.")
        return
    rules = yaml.safe_load(Path(args.config).read_text())
    profile = yaml.safe_load(Path(args.profile).read_text())
    cfg = profile_mod.build(rules, profile)
    if args.check_feeds:
        rss.check(cfg["sources"]["rss"]["feeds"], category_of(cfg))
        return
    today = date.today()

    raw = list(collect(cfg, args.fixtures))
    seen, offers = set(), []
    for o in raw:
        o = filters.classify(o, cfg["gpu"], cfg["ssd"], cfg.get("psu"), cfg.get("iphone"))
        if o and o.url not in seen:
            seen.add(o.url)
            offers.append(o)
    offers = filters.drop_suspects(offers, cfg["scoring"]["suspect_below_median"])

    hist = History(":memory:" if args.fixtures else cfg["history"]["db_path"])
    hist.annotate(offers, cfg["history"]["window_days"], today)
    ranked = rank(offers, cfg["scoring"]["top_n"])
    hist.record(offers, today)

    msg = notify.format_message(ranked, today.strftime("%d/%m/%Y"), cfg["gpu"]["max_price"], cfg["ssd"]["max_price"], cfg.get("psu"), cfg.get("iphone"))
    if not args.alerts_only:
        print(msg)

    footer = cfg.get("footer")
    if footer and not args.alerts_only:
        msg += "\n\n" + footer

    hits = hist.new_alerts(alerts.find(offers, cfg["targets"], cfg["drop_alert"]))
    alert_msg = notify.format_alert(hits, cfg["targets"], cfg["drop_alert"]) if hits else None
    if alert_msg and footer and any(o.source == "Shopee" for o in hits):
        alert_msg += "\n\n" + footer
    if alert_msg:
        print("\n" + alert_msg)
    if not (args.dry_run or args.fixtures):
        if alert_msg:                       # o alerta vai primeiro, separado do resumo do dia
            notify.send(alert_msg, cfg)
            hist.mark_alerted(hits, today)
        if not args.alerts_only:
            notify.send(msg, cfg)
        print("\n[enviado]" if (alert_msg or not args.alerts_only) else "\n[sem alertas novos]")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrompido (Ctrl+C).", file=sys.stderr)
        sys.exit(130)
