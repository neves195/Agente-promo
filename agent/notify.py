"""Entrega por WhatsApp. Segredos só via variáveis de ambiente."""
import os

import requests

from .models import Offer

MAX_LEN = 1500


def brl(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def psu_note(o: Offer) -> str:
    if not o.needs_new_psu:
        return ""
    cost = f" (+{brl(o.extra_cost)[:-3]} est.)" if o.extra_cost else ""
    return f"\n⚠️ Exige fonte nova{cost}"


def pix_note(o: Offer) -> str:
    if o.extra.get("pix_estimate"):
        return f"\n(≈ preço no Pix; preço de lista {brl(o.extra['feed_price'])} — confirme no app)"
    return ""


def format_message(ranked: dict[str, list[Offer]], today: str, gpu_max: float, ssd_max: float, psu: dict | None = None,
                   iphone: dict | None = None) -> str:
    lines = [f"🔥 *Ofertas do dia – {today}*"]
    titles = {"gpu": f"🎮 *Placas de vídeo (até {brl(gpu_max)[:-3]})*", "ssd": f"💾 *SSD 1TB (até {brl(ssd_max)[:-3]})*"}
    cats = ["gpu", "ssd"]
    if psu:
        titles["psu"] = f"🔌 *Fontes {psu['min_watts']}-{psu['max_watts']} W, 80 Plus (até {brl(psu['max_price'])[:-3]})*"
        cats.append("psu")
    if iphone:
        titles["iphone"] = f"📱 *iPhone {iphone['min_generation']} em diante (até {brl(iphone['max_price'])[:-3]})*"
        cats.append("iphone")
    for cat in cats:
        lines.append("")
        lines.append(titles[cat])
        if not ranked.get(cat):
            lines.append("Nada que valha a pena hoje.")
        for i, o in enumerate(ranked.get(cat, []), 1):
            desc = f" ({o.discount_vs_history:.0%} abaixo do normal)" if o.discount_vs_history >= 0.05 else ""
            name = o.title if len(o.title) <= 70 else o.title[:67] + "..."
            lines.append(f"{i}. {brl(o.price)}{desc} – {name}\n{o.url}{pix_note(o)}{psu_note(o)}")
    return "\n".join(lines)


def format_alert(hits: list[Offer], targets: dict[str, float], drop: dict | None = None) -> str:
    from .alerts import hit_drop, hit_target, target_for
    lines = ["🚨 *ALERTA DE PREÇO*"]
    for o in hits:
        name = o.title if len(o.title) <= 70 else o.title[:67] + "..."
        why = []
        if hit_target(o, targets):
            why.append(f"alvo {brl(target_for(o, targets))}")
        if hit_drop(o, drop):
            med = o.extra.get("history_median")
            why.append(f"{o.discount_vs_history:.0%} abaixo do normal" + (f" ({brl(med)})" if med else ""))
        lines.append(f"\n{brl(o.price)} ({'; '.join(why)}) – {name}\n{o.url}{pix_note(o)}{psu_note(o)}")
        if o.international:
            lines.append("⚠️ Internacional: confira imposto no carrinho, prazo e garantia.")
    return "\n".join(lines)


def _chunks(text: str, limit: int = MAX_LEN):
    """Divide em mensagens de até `limit` caracteres, preferindo cortar entre blocos e linhas."""
    pieces = []
    for block in text.split("\n\n"):
        if len(block) <= limit:
            pieces.append(block)
        else:                                   # bloco gigante: corta por linha
            buf = ""
            for line in block.split("\n"):
                if buf and len(buf) + len(line) + 1 > limit:
                    pieces.append(buf)
                    buf = ""
                buf += ("\n" if buf else "") + line[:limit]
            pieces.append(buf)
    buf = ""
    for piece in pieces:
        if buf and len(buf) + len(piece) + 2 > limit:
            yield buf
            buf = ""
        buf += ("\n\n" if buf else "") + piece
    if buf:
        yield buf


def _env(name: str) -> str:
    """Lê uma variável de ambiente obrigatória, com uma mensagem clara se faltar."""
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"Falta a variável de ambiente {name}. No PowerShell: $env:{name}=\"valor\" "
                         "(vale só para a janela aberta; veja o README).")
    return value


def normalize_phone(raw: str) -> str:
    """"(11) 99999-9999" ou "5511999999999" -> "+5511999999999" (Brasil por padrão)."""
    digits = "".join(c for c in raw if c.isdigit())
    if not digits.startswith("55") and len(digits) in (10, 11):
        digits = "55" + digits
    return "+" + digits


def send_whatsapp(text: str, provider: str) -> None:
    phone = normalize_phone(_env("WHATSAPP_PHONE"))
    for part in _chunks(text):
        if provider == "callmebot":
            r = requests.get("https://api.callmebot.com/whatsapp.php", timeout=30,
                             params={"phone": phone, "text": part, "apikey": _env("CALLMEBOT_APIKEY")})
        elif provider == "twilio":
            sid = _env("TWILIO_ACCOUNT_SID")
            r = requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", timeout=30,
                              auth=(sid, _env("TWILIO_AUTH_TOKEN")),
                              data={"From": f"whatsapp:{_env('TWILIO_WHATSAPP_FROM')}",
                                    "To": f"whatsapp:{phone}", "Body": part})
        else:
            raise ValueError(f"provider desconhecido: {provider}")
        r.raise_for_status()


TELEGRAM_LIMIT = 3800          # o limite do Telegram é 4096 por mensagem


def _telegram_api(token: str, method: str, **fields) -> dict:
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", data=fields, timeout=30)
    if not r.ok:
        # não propaga o HTTPError: a URL dele contém o token do bot
        try:
            detail = r.json().get("description", "")
        except ValueError:
            detail = ""
        raise RuntimeError(f"Telegram respondeu {r.status_code}: {detail}")
    return r.json()


def send_telegram(text: str) -> None:
    token, chat_id = _env("TELEGRAM_BOT_TOKEN"), _env("TELEGRAM_CHAT_ID")
    plain = text.replace("*", "")            # o texto usa *negrito* do WhatsApp; no Telegram vai como texto simples
    for part in _chunks(plain, TELEGRAM_LIMIT):
        _telegram_api(token, "sendMessage", chat_id=chat_id, text=part, disable_web_page_preview="true")


def telegram_find_chats() -> dict[int, str]:
    """Lista os chats que já escreveram para o bot (para descobrir o seu TELEGRAM_CHAT_ID)."""
    data = _telegram_api(_env("TELEGRAM_BOT_TOKEN"), "getUpdates")
    found = {}
    for update in data.get("result", []):
        chat = (update.get("message") or update.get("channel_post") or {}).get("chat") or {}
        if "id" in chat:
            found[chat["id"]] = chat.get("first_name") or chat.get("title") or chat.get("username") or ""
    return found


def send(text: str, cfg: dict) -> None:
    """Envia pelo canal escolhido em profile.yaml (delivery.channel)."""
    channel = (cfg.get("delivery") or {}).get("channel", "whatsapp")
    if channel == "telegram":
        send_telegram(text)
    elif channel == "whatsapp":
        send_whatsapp(text, cfg["whatsapp"]["provider"])
    else:
        raise ValueError(f"canal de entrega desconhecido: {channel!r} (use telegram ou whatsapp)")
