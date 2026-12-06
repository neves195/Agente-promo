"""Combina regras gerais (config.yaml) + perfil do usuário (profile.yaml) na config efetiva.

É aqui que "o PC do usuário" vira regra de filtro. O resto do agente (filters, scoring)
só enxerga a config efetiva e não sabe de onde ela veio.
"""


def gpu_watts_limit(profile: dict, rules: dict) -> float:
    psu = profile["setup"]["psu"]
    return psu["watts"] * rules["gpu"]["psu_limit_factor"][psu.get("quality", "standard")]


def build(rules: dict, profile: dict) -> dict:
    limit = gpu_watts_limit(profile, rules)
    wants_gpu, wants_ssd = profile["wants"]["gpu"], profile["wants"]["ssd"]

    allowed = {m: v["perf"] for m, v in rules["gpu"]["catalog"].items() if v["watts"] <= limit}
    if not allowed:
        raise ValueError(f"Nenhuma GPU do catálogo cabe numa fonte com limite de {limit:.0f}W para a GPU")

    gpu = {**rules["gpu"], **wants_gpu, "allowed": allowed, "watts_limit": limit}
    ssd = {**rules["ssd"], **wants_ssd,
           "nvme_only": profile["setup"]["motherboard"].get("m2_slots", 0) > 0}
    return {**rules, "gpu": gpu, "ssd": ssd, "delivery": profile.get("delivery", {})}
