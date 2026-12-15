"""Alertas: preço-alvo (você define o valor) e queda de preço (X% abaixo do normal dos últimos dias)."""
from .models import Offer


def target_for(offer: Offer, targets: dict[str, float]) -> float | None:
    key = offer.model_key if offer.category in ("gpu", "iphone") else offer.category
    return targets.get(key)


def hit_target(offer: Offer, targets: dict[str, float]) -> bool:
    t = target_for(offer, targets)
    return t is not None and offer.price <= t


def hit_drop(offer: Offer, drop: dict | None) -> bool:
    """Queda de preço: só vale com histórico (o desconto é medido contra a mediana dos últimos dias)."""
    if not drop or offer.category not in drop["categories"]:
        return False
    return offer.discount_vs_history >= drop["percent"] / 100


def find(offers: list[Offer], targets: dict[str, float], drop: dict | None = None) -> list[Offer]:
    hits = [o for o in offers if hit_target(o, targets) or hit_drop(o, drop)]
    return sorted(hits, key=lambda o: o.price)
