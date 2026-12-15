"""Combina regras gerais (config.yaml) + perfil do usuário (profile.yaml) na config efetiva.

É aqui que "o PC do usuário" vira regra de filtro. O resto do agente (filters, scoring)
só enxerga a config efetiva e não sabe de onde ela veio.
"""


def gpu_watts_limit(profile: dict, rules: dict) -> float:
    psu = profile["setup"]["psu"]
    return psu["watts"] * rules["gpu"]["psu_limit_factor"][psu.get("quality", "standard")]


def build(rules: dict, profile: dict) -> dict:
    current_limit = gpu_watts_limit(profile, rules)
    upgrade = profile.get("psu_upgrade")
    factor = rules["gpu"]["psu_limit_factor"]
    upgrade_limit = upgrade["watts"] * factor[upgrade.get("quality", "standard")] if upgrade else current_limit
    limit = max(current_limit, upgrade_limit)
    wants_gpu, wants_ssd = profile["wants"]["gpu"], profile["wants"]["ssd"]
    wants_psu = profile["wants"].get("psu")

    catalog = rules["gpu"]["catalog"]
    allowed = {m: v["perf"] for m, v in catalog.items() if v["watts"] <= limit}
    needs_new_psu = {m for m, v in catalog.items() if current_limit < v["watts"] <= limit}
    if not allowed:
        raise ValueError(f"Nenhuma GPU do catálogo cabe numa fonte com limite de {limit:.0f}W para a GPU")

    gpu = {**rules["gpu"], **wants_gpu, "allowed": allowed, "watts_limit": current_limit,
           "needs_new_psu": needs_new_psu,
           "psu_upgrade_cost": float(upgrade.get("est_cost", 0)) if upgrade else 0.0}
    ssd = {**rules["ssd"], **wants_ssd,
           "nvme_only": profile["setup"]["motherboard"].get("m2_slots", 0) > 0}
    psu = {**rules["psu"], **wants_psu} if wants_psu and "psu" in rules else None
    wants_iphone = profile["wants"].get("iphone")
    iphone = {**rules["iphone"], **wants_iphone} if wants_iphone and "iphone" in rules else None
    targets = {str(k).lower(): float(v) for k, v in (profile.get("alerts", {}).get("targets") or {}).items()}
    for key in targets:
        if key not in ("ssd", "psu") and not key.startswith("iphone") and key not in rules["gpu"]["catalog"]:
            raise ValueError(f"Alvo de preço para modelo desconhecido: {key!r}")
        if key not in ("ssd", "psu") and not key.startswith("iphone") and key not in allowed:
            raise ValueError(f"{key!r} passa do limite de consumo mesmo com a fonte nova do perfil ({limit:.0f}W); ajuste psu/psu_upgrade ou tire o alvo")
    drop = (profile.get("alerts", {}).get("drop") or None)
    if drop:
        if not 1 <= float(drop["percent"]) <= 90:
            raise ValueError("alerts.drop.percent deve estar entre 1 e 90")
        drop = {"percent": float(drop["percent"]), "categories": list(drop.get("categories") or ["gpu"])}
    return {**rules, "drop_alert": drop, "gpu": gpu, "ssd": ssd, "psu": psu, "iphone": iphone, "delivery": profile.get("delivery", {}), "footer": (profile.get("footer") or "").strip(), "targets": targets}
