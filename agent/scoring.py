from .models import Offer


def score(offer: Offer) -> float:
    if offer.category in ("gpu", "psu", "iphone"):
        base = offer.perf / (offer.price + offer.extra_cost) * 1000   # GPU: desempenho por R$1000 (já com a fonte nova, se precisar); fonte: watts por R$1000
    else:
        base = 1000 / offer.price * 1000                # TB por R$1000 (1TB fixo)
    bonus = 1 + max(offer.discount_vs_history, 0) * 2   # queda de preço real pesa mais
    bonus += 0.05 if offer.free_shipping else 0
    bonus += 0.05 if offer.official_store else 0
    return base * bonus


def rank(offers: list[Offer], top_n: int) -> dict[str, list[Offer]]:
    out: dict[str, list[Offer]] = {"gpu": [], "ssd": [], "psu": [], "iphone": []}
    for o in offers:
        o.score = score(o)
        out[o.category].append(o)
    for cat in out:
        out[cat].sort(key=lambda x: x.score, reverse=True)
        out[cat] = out[cat][:top_n]
    return out
