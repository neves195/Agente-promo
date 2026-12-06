"""Alertas de preço-alvo: avisa quando uma oferta que passou nos filtros chega no preço que você definiu."""
from .models import Offer


def target_for(offer: Offer, targets: dict[str, float]) -> float | None:
    key = offer.model_key if offer.category == "gpu" else "ssd"
    return targets.get(key)


def find(offers: list[Offer], targets: dict[str, float]) -> list[Offer]:
    hits = [o for o in offers if (t := target_for(o, targets)) is not None and o.price <= t]
    return sorted(hits, key=lambda o: o.price)
