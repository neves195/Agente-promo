"""Uso:
  python -m agent.run --dry-run                 # busca de verdade, só imprime
  python -m agent.run --fixtures tests/fixtures # offline, usa JSONs de exemplo
  python -m agent.run                           # busca e envia no WhatsApp
  python -m agent.run --discover https://site-de-promocoes.com.br   # lista feeds RSS da página
  python -m agent.run --check-feeds             # testa os feeds do config.yaml
"""
import argparse
import json
from datetime import date
from pathlib import Path

import yaml

from . import alerts, filters, notify, profile as profile_mod
from .history import History
from .scoring import rank
from .sources import mercadolivre, rss


def category_of(cfg: dict):
    def inner(title):
        if filters.match_gpu(title, cfg["gpu"]):
            return "gpu"
        return "ssd" if filters.match_ssd(title, cfg["ssd"]) else None
    return inner


def collect(cfg: dict, fixtures: str | None):
    if fixtures:
        for cat in ("gpu", "ssd"):
            payload = json.loads((Path(fixtures) / f"ml_{cat}.json").read_text())
            yield from mercadolivre.parse(payload, cat)
        feed = Path(fixtures) / "feed.xml"
        if feed.exists():
            yield from rss.parse(feed.read_text(), category_of(cfg), "Feed (exemplo)")
        return
    src = cfg["sources"]
    if src["mercadolivre"]["enabled"]:
        for cat in ("gpu", "ssd"):
            yield from mercadolivre.fetch(cfg[cat]["queries"], cat, src["mercadolivre"]["limit"])
    if src["rss"]["enabled"] and src["rss"]["feeds"]:
        yield from rss.fetch(src["rss"]["feeds"], category_of(cfg))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--profile", default="profile.yaml")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fixtures")
    ap.add_argument("--discover", metavar="URL")
    ap.add_argument("--check-feeds", action="store_true")
    args = ap.parse_args(argv)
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
        o = filters.classify(o, cfg["gpu"], cfg["ssd"])
        if o and o.url not in seen:
            seen.add(o.url)
            offers.append(o)
    offers = filters.drop_suspects(offers, cfg["scoring"]["suspect_below_median"])

    hist = History(":memory:" if args.fixtures else cfg["history"]["db_path"])
    hist.annotate(offers, cfg["history"]["window_days"], today)
    ranked = rank(offers, cfg["scoring"]["top_n"])
    hist.record(offers, today)

    msg = notify.format_message(ranked, today.strftime("%d/%m/%Y"), cfg["gpu"]["max_price"], cfg["ssd"]["max_price"])
    print(msg)

    hits = hist.new_alerts(alerts.find(offers, cfg["targets"]))
    alert_msg = notify.format_alert(hits, cfg["targets"]) if hits else None
    if alert_msg:
        print("\n" + alert_msg)
    if not (args.dry_run or args.fixtures):
        if alert_msg:                       # o alerta vai primeiro, separado do resumo do dia
            notify.send_whatsapp(alert_msg, cfg["whatsapp"]["provider"])
            hist.mark_alerted(hits, today)
        notify.send_whatsapp(msg, cfg["whatsapp"]["provider"])
        print("\n[enviado no WhatsApp]")


if __name__ == "__main__":
    main()
