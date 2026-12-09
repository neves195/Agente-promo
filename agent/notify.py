"""Entrega por WhatsApp. Segredos só via variáveis de ambiente."""
import os

import requests

from .models import Offer

MAX_LEN = 1500


def brl(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_message(ranked: dict[str, list[Offer]], today: str, gpu_max: float, ssd_max: float) -> str:
    lines = [f"🔥 *Ofertas do dia – {today}*"]
    titles = {"gpu": f"🎮 *Placas de vídeo (até {brl(gpu_max)[:-3]})*", "ssd": f"💾 *SSD 1TB (até {brl(ssd_max)[:-3]})*"}
    for cat in ("gpu", "ssd"):
        lines.append("")
        lines.append(titles[cat])
        if not ranked[cat]:
            lines.append("Nada que valha a pena hoje.")
        for i, o in enumerate(ranked[cat], 1):
            desc = f" ({o.discount_vs_history:.0%} abaixo do normal)" if o.discount_vs_history >= 0.05 else ""
            name = o.title if len(o.title) <= 70 else o.title[:67] + "..."
            lines.append(f"{i}. {brl(o.price)}{desc} – {name}\n{o.url}")
    return "\n".join(lines)


def format_alert(hits: list[Offer], targets: dict[str, float]) -> str:
    lines = ["🚨 *ALERTA DE PREÇO-ALVO*"]
    for o in hits:
        t = targets.get(o.model_key if o.category == "gpu" else "ssd", o.price)
        name = o.title if len(o.title) <= 70 else o.title[:67] + "..."
        lines.append(f"\n{brl(o.price)} (alvo {brl(t)}) – {name}\n{o.url}")
        if o.international:
            lines.append("⚠️ Internacional: confira imposto no carrinho, prazo e garantia.")
    return "\n".join(lines)


def _chunks(text: str):
    buf = ""
    for block in text.split("\n\n"):
        if len(buf) + len(block) + 2 > MAX_LEN and buf:
            yield buf
            buf = ""
        buf += ("\n\n" if buf else "") + block
    if buf:
        yield buf


def normalize_phone(raw: str) -> str:
    """"(11) 99999-9999" ou "5511999999999" -> "+5511999999999" (Brasil por padrão)."""
    digits = "".join(c for c in raw if c.isdigit())
    if not digits.startswith("55") and len(digits) in (10, 11):
        digits = "55" + digits
    return "+" + digits


def send_whatsapp(text: str, provider: str) -> None:
    phone = normalize_phone(os.environ["WHATSAPP_PHONE"])
    for part in _chunks(text):
        if provider == "callmebot":
            r = requests.get("https://api.callmebot.com/whatsapp.php", timeout=30,
                             params={"phone": phone, "text": part, "apikey": os.environ["CALLMEBOT_APIKEY"]})
        elif provider == "twilio":
            sid = os.environ["TWILIO_ACCOUNT_SID"]
            r = requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", timeout=30,
                              auth=(sid, os.environ["TWILIO_AUTH_TOKEN"]),
                              data={"From": f"whatsapp:{os.environ['TWILIO_WHATSAPP_FROM']}",
                                    "To": f"whatsapp:{phone}", "Body": part})
        else:
            raise ValueError(f"provider desconhecido: {provider}")
        r.raise_for_status()
