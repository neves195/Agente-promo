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


VRAM_SIZES = {2, 3, 4, 6, 8, 10, 12, 16, 20, 24}


def vram_gb(t: str) -> int | None:
    """Primeira quantidade de VRAM plausível citada no título normalizado (ex.: '8gb'), ou None."""
    for m in re.finditer(r"(?<![0-9])(\d{1,2}) ?gb\b", t):
        if int(m.group(1)) in VRAM_SIZES:
            return int(m.group(1))
    return None


def _find_model(t: str, models) -> str | None:
    # tenta do modelo mais específico (mais longo) para o menos específico
    for model in sorted(models, key=len, reverse=True):
        suffix = "" if re.search(r"\b(ti|xt|super)$", model) else r"(?!\s*(ti|xt|super)\b)"
        if re.search(rf"(?<![a-z0-9]){re.escape(model)}{suffix}(?![a-z0-9])", t):
            return model
    return None


def explain_gpu(title: str, cfg: dict):
    """Devolve ((modelo, desempenho), None) se serve, ou (None, motivo da recusa)."""
    t = norm(title)
    for w in cfg["exclude_words"]:
        if _has_word(t, w):
            return None, f"palavra excluída: {w}"
    model = _find_model(t, cfg["allowed"])
    if model is None:
        too_big = _find_model(t, cfg.get("catalog") or {})
        if too_big:
            return None, f"{too_big.upper()} consome mais do que a fonte aguenta"
        return None, "modelo fora do catálogo"
    min_vram, vram = cfg.get("min_vram_gb"), vram_gb(t)
    if min_vram and vram is not None and vram < min_vram:
        return None, f"VRAM de {vram}GB (mínimo {min_vram}GB)"
    return (model, float(cfg["allowed"][model])), None


def match_gpu(title: str, cfg: dict) -> tuple[str, float] | None:
    return explain_gpu(title, cfg)[0]


def explain_ssd(title: str, cfg: dict):
    """Devolve (chave "ssd:marca", None) se serve, ou (None, motivo da recusa)."""
    t = norm(title)
    for w in cfg["exclude_words"]:
        if _has_word(t, w):
            return None, f"palavra excluída: {w}"
    cap = cfg["capacity"].lower()
    if not (re.search(rf"(?<![0-9]){re.escape(cap)}\b", t) or re.search(r"(?<![0-9])1000 ?gb", t)):
        return None, f"não é de {cfg['capacity'].upper()}"
    if cfg.get("nvme_only") and not ("nvme" in t or "m 2" in t or "m.2" in t):
        return None, "não é NVMe/M.2"
    if cfg.get("nvme_only") and re.search(r"\bsata\b", t) and "nvme" not in t:
        return None, "é SATA"
    for brand in cfg["trusted_brands"]:
        if _has_word(t, brand):
            return f"ssd:{norm(brand)}", None
    return None, "marca fora da lista de confiáveis"


def match_ssd(title: str, cfg: dict) -> str | None:
    return explain_ssd(title, cfg)[0]


def psu_watts(t: str) -> int | None:
    """Potência citada no título normalizado ("500 w"), ignorando "80 plus"."""
    m = re.search(r"(?<![0-9])(\d{3,4}) ?w\b", t)
    return int(m.group(1)) if m else None


def explain_psu(title: str, cfg: dict):
    """Devolve ((chave "psu:marca", watts), None) se a fonte serve, ou (None, motivo da recusa)."""
    t = norm(title)
    for w in cfg["exclude_words"]:
        if _has_word(t, w):
            return None, f"palavra excluída: {w}"
    if not re.search(r"\bfonte\b", t):
        return None, "não é uma fonte de PC"
    watts = psu_watts(t)
    if watts is None:
        return None, "sem potência no título"
    if not (cfg["min_watts"] <= watts <= cfg["max_watts"]):
        return None, f"{watts}W fora da faixa {cfg['min_watts']}-{cfg['max_watts']}W"
    if cfg.get("require_80plus") and not re.search(r"80 ?plus", t):
        return None, "sem certificação 80 Plus no título"
    for brand in cfg["trusted_brands"]:
        if _has_word(t, brand):
            return (f"psu:{norm(brand)}", float(watts)), None
    return None, "marca fora da lista de confiáveis"


def match_psu(title: str, cfg: dict):
    return explain_psu(title, cfg)[0]


IPHONE_RE = re.compile(r"(?<![a-z0-9])iphone (\d{2})(?:\s?(pro max|pro|plus|air|e))?(?![a-z0-9])")
IPHONE_BASE = {15: 100, 16: 115, 17: 130, 18: 145, 19: 160}          # desempenho/geração (aproximado)
IPHONE_VARIANT = {None: 0, "e": -10, "plus": 3, "air": 5, "pro": 12, "pro max": 15}


def explain_iphone(title: str, cfg: dict):
    """Devolve (("iphone 16 pro", pontuação), None) se serve, ou (None, motivo da recusa)."""
    t = norm(title)
    for w in cfg["exclude_words"]:
        if _has_word(t, w):
            return None, f"palavra excluída: {w}"
    m = IPHONE_RE.search(t)
    if not m:
        return None, "não é um iPhone identificável"
    gen, variant = int(m.group(1)), m.group(2)
    if gen < cfg["min_generation"] or gen not in IPHONE_BASE:
        return None, f"iPhone {gen} é anterior ao {cfg['min_generation']}"
    key = f"iphone {gen}" + (f" {variant}" if variant else "")
    return (key, float(IPHONE_BASE[gen] + IPHONE_VARIANT[variant])), None


def match_iphone(title: str, cfg: dict):
    return explain_iphone(title, cfg)[0]


def classify(offer: Offer, gpu_cfg: dict, ssd_cfg: dict, psu_cfg: dict | None = None,
             iphone_cfg: dict | None = None) -> Offer | None:
    """Preenche category/model_key/perf ou devolve None se a oferta não serve."""
    if offer.category == "gpu":
        m = match_gpu(offer.title, gpu_cfg)
        cfg = gpu_cfg
        if not m or not (cfg["min_price"] <= offer.price <= cfg["max_price"]):
            return None
        offer.model_key, offer.perf = m
        offer.needs_new_psu = m[0] in cfg.get("needs_new_psu", ())
        offer.extra_cost = cfg.get("psu_upgrade_cost", 0.0) if offer.needs_new_psu else 0.0
        return offer
    if offer.category == "ssd":
        key = match_ssd(offer.title, ssd_cfg)
        if not key or not (ssd_cfg["min_price"] <= offer.price <= ssd_cfg["max_price"]):
            return None
        offer.model_key = key
        return offer
    if offer.category == "iphone" and iphone_cfg:
        m = match_iphone(offer.title, iphone_cfg)
        if not m or not (iphone_cfg["min_price"] <= offer.price <= iphone_cfg["max_price"]):
            return None
        offer.model_key, offer.perf = m
        return offer
    if offer.category == "psu" and psu_cfg:
        m = match_psu(offer.title, psu_cfg)
        if not m or not (psu_cfg["min_price"] <= offer.price <= psu_cfg["max_price"]):
            return None
        offer.model_key, offer.perf = m
        return offer
    return None


def _group(o: Offer) -> str:
    return o.model_key if o.category in ("gpu", "iphone") else o.category


def drop_suspects(offers: list[Offer], ratio: float) -> list[Offer]:
    """Descarta preços muito abaixo da mediana do mesmo grupo (modelo de GPU / SSD em geral)."""
    groups: dict[str, list[float]] = {}
    for o in offers:
        groups.setdefault(_group(o), []).append(o.price)
    kept = []
    for o in offers:
        prices = groups[_group(o)]
        if len(prices) >= 3 and o.price < statistics.median(prices) * ratio:
            continue
        kept.append(o)
    return kept
