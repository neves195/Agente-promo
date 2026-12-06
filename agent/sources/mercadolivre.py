import os

import requests

API = "https://api.mercadolibre.com"


def _token() -> str | None:
    cid, secret = os.getenv("ML_CLIENT_ID"), os.getenv("ML_CLIENT_SECRET")
    if not (cid and secret):
        return None
    r = requests.post(f"{API}/oauth/token", timeout=20, data={
        "grant_type": "client_credentials", "client_id": cid, "client_secret": secret})
    r.raise_for_status()
    return r.json()["access_token"]


def _is_international(item: dict) -> bool:
    """Heurística: o campo exato da API deve ser confirmado numa busca real (ver README).
    Anúncios de fora costumam vir com título em espanhol ("Tarjeta de Video")."""
    mode = item.get("international_delivery_mode")
    return (mode not in (None, "none")) or "tarjeta" in item.get("title", "").lower()


def parse(payload: dict, category: str):
    """Converte a resposta JSON da busca do ML em Offers (só itens novos)."""
    from ..models import Offer
    for it in payload.get("results", []):
        if it.get("condition") not in (None, "new") or not it.get("price"):
            continue
        yield Offer(
            source="Mercado Livre", title=it["title"], price=float(it["price"]),
            url=it["permalink"], category=category,
            free_shipping=bool(it.get("shipping", {}).get("free_shipping")),
            official_store=bool(it.get("official_store_id")),
            international=_is_international(it),
        )


def fetch(queries: list[str], category: str, limit: int = 50):
    headers = {}
    token = _token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for q in queries:
        r = requests.get(f"{API}/sites/MLB/search", params={"q": q, "limit": limit, "condition": "new"},
                         headers=headers, timeout=20)
        r.raise_for_status()
        yield from parse(r.json(), category)
