"""Filtros de compatibilidade e anti-golpe. Tudo puro (sem rede) para ser testável."""
import re
import statistics
import unicodedata

from .models import Offer


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"([a-z])(\d)", r"\1 \2", t)      # "rtx4060" -> "rtx 4060"
    t = re.sub(r"[-_/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(norm(word))}(?![a-z0-9])", text) is not None


def match_gpu(title: str, cfg: dict) -> tuple[str, float] | None:
    t = norm(title)
    if any(_has_word(t, w) for w in cfg["exclude_words"]):
        return None
    # tenta do modelo mais específico (mais longo) para o menos específico
    for model in sorted(cfg["allowed"], key=len, reverse=True):
        suffix = "" if re.search(r"\b(ti|xt|super)$", model) else r"(?!\s*(ti|xt|super)\b)"
        if re.search(rf"(?<![a-z0-9]){re.escape(model)}{suffix}(?![a-z0-9])", t):
            return model, float(cfg["allowed"][model])
    return None


def match_ssd(title: str, cfg: dict) -> str | None:
    t = norm(title)
    if any(_has_word(t, w) for w in cfg["exclude_words"]):
        return None
    cap = cfg["capacity"].lower()
    if not (re.search(rf"(?<![0-9]){re.escape(cap)}\b", t) or re.search(r"(?<![0-9])1000 ?gb", t)):
        return None
    if cfg.get("nvme_only") and not ("nvme" in t or "m 2" in t or "m.2" in t):
        return None
    if cfg.get("nvme_only") and re.search(r"\bsata\b", t) and "nvme" not in t:
        return None
    for brand in cfg["trusted_brands"]:
        if _has_word(t, brand):
            return f"ssd:{norm(brand)}"
    return None


def classify(offer: Offer, gpu_cfg: dict, ssd_cfg: dict) -> Offer | None:
    """Preenche category/model_key/perf ou devolve None se a oferta não serve."""
    if offer.category == "gpu":
        m = match_gpu(offer.title, gpu_cfg)
        cfg = gpu_cfg
        if not m or not (cfg["min_price"] <= offer.price <= cfg["max_price"]):
            return None
        offer.model_key, offer.perf = m
        return offer
    if offer.category == "ssd":
        key = match_ssd(offer.title, ssd_cfg)
        if not key or not (ssd_cfg["min_price"] <= offer.price <= ssd_cfg["max_price"]):
            return None
        offer.model_key = key
        return offer
    return None


def drop_suspects(offers: list[Offer], ratio: float) -> list[Offer]:
    """Descarta preços muito abaixo da mediana do mesmo grupo (modelo de GPU / SSD em geral)."""
    groups: dict[str, list[float]] = {}
    for o in offers:
        groups.setdefault(o.model_key if o.category == "gpu" else "ssd", []).append(o.price)
    kept = []
    for o in offers:
        prices = groups[o.model_key if o.category == "gpu" else "ssd"]
        if len(prices) >= 3 and o.price < statistics.median(prices) * ratio:
            continue
        kept.append(o)
    return kept
