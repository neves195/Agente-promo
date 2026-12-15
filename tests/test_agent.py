import json
from pathlib import Path

import yaml

from agent import filters, profile
from agent.run import main

ROOT = Path(__file__).parent.parent
RULES = yaml.safe_load((ROOT / "config.yaml").read_text())
PROFILE = yaml.safe_load((ROOT / "profile.yaml").read_text())
CFG = profile.build(RULES, PROFILE)
G, S = CFG["gpu"], CFG["ssd"]


def test_gpu_models_and_variants():
    assert filters.match_gpu("Placa RTX4060 8GB PNY", G)[0] == "rtx 4060"
    assert filters.match_gpu("RTX 4060 Ti 8GB", G)[0] == "rtx 4060 ti"
    assert filters.match_gpu("RX 7600 XT 16GB", G)[0] == "rx 7600 xt"  # 190W: só com fonte nova
    assert "rx 7600 xt" in G["needs_new_psu"] and "rx 7600" not in G["needs_new_psu"]
    assert filters.match_gpu("RTX 4090", G) is None
    assert filters.match_gpu("RTX 3050 usada", G) is None


def test_ssd_rules():
    assert filters.match_ssd("SSD Kingston NV3 1TB M.2 NVMe", S) == "ssd:kingston"
    assert filters.match_ssd("SSD Kingston A400 1TB SATA", S) is None
    assert filters.match_ssd("SSD Genérico 1TB NVMe", S) is None
    assert filters.match_ssd("SSD Crucial P3 2TB NVMe", S) is None
    assert filters.match_ssd("SSD Externo Samsung T7 1TB NVMe", S) is None


def test_end_to_end_offline(capsys):
    main(["--fixtures", str(Path(__file__).parent / "fixtures")])
    out = capsys.readouterr().out
    assert "MLB-5" in out and "MLB-12" in out          # RX 7600 e WD SN580 entram
    assert "MLB-8 " not in out and not out.count("MLB-8\n")   # R$700 numa 4060: suspeito
    for bad in ("MLB-6", "MLB-7", "MLB-13", "MLB-14", "MLB-15", "MLB-16"):
        assert (bad + "\n") not in out + "\n"


def test_profile_drives_gpu_limit():
    assert round(G["watts_limit"]) == 165                       # fonte ATUAL: 500W qualidade low
    assert "rx 7600" in G["allowed"] and "rx 7600" not in G["needs_new_psu"]
    assert "rtx 3060" in G["needs_new_psu"]                     # 170W: exige a fonte nova do perfil
    assert "rtx 5080" not in G["allowed"]                       # 360W: nem com a fonte nova (650W good = 325W)
    no_upgrade = {k: v for k, v in PROFILE.items() if k != "psu_upgrade"}
    g2 = profile.build(RULES, no_upgrade)["gpu"]
    assert "rtx 3060" not in g2["allowed"] and not g2["needs_new_psu"]
    strong = {**PROFILE, "setup": {**PROFILE["setup"], "psu": {"watts": 750, "quality": "good"}}}
    assert "rtx 5070" in profile.build(RULES, strong)["gpu"]["allowed"]
    assert "rtx 5070" not in profile.build(RULES, strong)["gpu"]["needs_new_psu"]   # a fonte atual já aguenta


def test_no_m2_slot_accepts_sata():
    old = {**PROFILE, "setup": {**PROFILE["setup"], "motherboard": {"model": "x", "m2_slots": 0}}}
    assert profile.build(RULES, old)["ssd"]["nvme_only"] is False


def test_rss_and_atom_parsing():
    from agent.run import category_of
    from agent.sources import rss
    cat = category_of(CFG)
    offers = list(rss.parse((Path(__file__).parent / "fixtures/feed.xml").read_text(), cat))
    assert {(o.category, o.price) for o in offers} == {("gpu", 1349.90), ("ssd", 379.0)}
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>RTX 4060 8GB R$ 1.799</title>
              <link href="https://x/1"/></entry></feed>"""
    assert [o.price for o in rss.parse(atom, cat)] == [1799.0]
    assert rss.extract_price("por R$ 59") == 59.0 and rss.extract_price("De R$ 1.000 por R$ 799,90") == 799.90 and rss.extract_price("sem preço") is None


def test_target_alerts_and_dedup():
    from datetime import date
    from agent import alerts, notify
    from agent.history import History
    from agent.models import Offer
    targets = {"rtx 5060": 2400.0}
    mk = lambda price, url, intl=False: Offer("ML", "Placa RTX 5060 8GB", price, url, "gpu", "rtx 5060", international=intl)
    offers = [mk(2300, "u1"), mk(2500, "u2"), mk(2399, "u3", True),
              Offer("ML", "RTX 5050", 100, "u4", "gpu", "rtx 5050")]
    hits = alerts.find(offers, targets)
    assert [o.url for o in hits] == ["u1", "u3"]                       # u2 acima do alvo; 5050 sem alvo
    h = History(":memory:")
    assert len(h.new_alerts(hits)) == 2
    h.mark_alerted(hits, date(2026, 12, 6))
    assert h.new_alerts(hits) == []                                    # não repete o mesmo alerta
    assert [o.url for o in h.new_alerts([mk(2200, "u1")])] == ["u1"]   # preço caiu mais: avisa de novo
    msg = notify.format_alert(hits, targets)
    assert "ALERTA" in msg and "Internacional" in msg and "R$ 2.300,00" in msg


def test_profile_rejects_bad_targets():
    import pytest
    bad = {**PROFILE, "alerts": {"targets": {"rtx 9999": 1000}}}
    with pytest.raises(ValueError):
        profile.build(RULES, bad)
    too_strong = {**PROFILE, "alerts": {"targets": {"rtx 5080": 6000}}}
    with pytest.raises(ValueError):
        profile.build(RULES, too_strong)


def test_ml_international_flag():
    from agent.sources import mercadolivre
    payload = {"results": [{"title": "Tarjeta De Video RTX 5050", "price": 2479.0, "permalink": "x", "condition": "new"}]}
    assert next(mercadolivre.parse(payload, "gpu")).international is True


def test_shopee_feed_parsing():
    from agent.run import category_of
    from agent.sources import shopee
    opts = {**RULES["sources"]["shopee"], "pix_discount_percent": 0}
    with open(ROOT / "tests/fixtures/shopee_feed.csv", encoding="utf-8", newline="") as fh:
        offers = {o.url.rsplit("/", 1)[-1]: o for o in shopee.parse(fh, category_of(CFG), opts)}
    assert set(offers) == {"111", "112", "116"}          # fora: marca-texto, usada e loja nota 3.9
    assert offers["111"].price == 2199.0 and offers["111"].category == "gpu" and not offers["111"].international
    assert offers["112"].international is True            # cb_option "Cross border"
    assert offers["116"].category == "ssd" and offers["116"].official_store
    assert offers["111"].url.startswith("https://shopee.com.br/product/")   # link normal, sem afiliado
    with open(ROOT / "tests/fixtures/shopee_feed.csv", encoding="utf-8", newline="") as fh:
        aff = list(shopee.parse(fh, category_of(CFG), {**opts, "use_affiliate_links": True}))
    assert all(o.url.startswith("https://s.shopee.com.br/") for o in aff)


def test_failing_source_does_not_break_run(monkeypatch, capsys):
    from agent import run
    def boom(*a, **k):                      # como a busca real: o erro surge ao iterar
        raise RuntimeError("403")
        yield
    monkeypatch.setattr(run.mercadolivre, "fetch", boom)
    cfg = {**CFG, "sources": {**CFG["sources"], "shopee": {"enabled": False}, "rss": {"enabled": False, "feeds": []}}}
    assert list(run.collect(cfg, None)) == []
    assert "fonte Mercado Livre falhou" in capsys.readouterr().err


def test_phone_normalization():
    from agent.notify import normalize_phone
    assert normalize_phone("(11) 99999-9999") == "+5511999999999"
    assert normalize_phone("5511999999999") == "+5511999999999"
    assert normalize_phone("+55 11 99999-9999") == "+5511999999999"


class _Resp:
    def __init__(self, ok=True, status=200, body=None):
        self.ok, self.status_code, self._body = ok, status, body or {}

    def json(self):
        return self._body


def test_telegram_send_chunks_plain_text_and_no_token_leak(monkeypatch):
    from agent import notify
    calls = []
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:SEGREDO")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(notify.requests, "post", lambda url, **kw: calls.append((url, kw["data"])) or _Resp())
    big = "🎮 *Título*\n\n" + "\n\n".join(f"{i}. item " + "x" * 400 for i in range(20))
    notify.send_telegram(big)
    assert len(calls) > 1 and all(len(d["text"]) <= notify.TELEGRAM_LIMIT for _, d in calls)
    assert all("*" not in d["text"] and d["chat_id"] == "42" for _, d in calls)
    # erro da API: a mensagem não pode conter o token
    monkeypatch.setattr(notify.requests, "post",
                        lambda url, **kw: _Resp(False, 401, {"description": "Unauthorized"}))
    import pytest
    with pytest.raises(RuntimeError) as e:
        notify.send_telegram("oi")
    assert "SEGREDO" not in str(e.value) and "401" in str(e.value)


def test_find_chat_id_and_dispatch(monkeypatch):
    from agent import notify
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    body = {"result": [{"message": {"chat": {"id": 777, "first_name": "Ana"}}}, {"edited_message": {}}]}
    monkeypatch.setattr(notify.requests, "post", lambda url, **kw: _Resp(body=body))
    assert notify.telegram_find_chats() == {777: "Ana"}
    sent = []
    monkeypatch.setattr(notify, "send_telegram", lambda t: sent.append(("tg", t)))
    monkeypatch.setattr(notify, "send_whatsapp", lambda t, p: sent.append(("wa", p)))
    notify.send("a", {"delivery": {"channel": "telegram"}})
    notify.send("b", {"delivery": {"channel": "whatsapp"}, "whatsapp": {"provider": "callmebot"}})
    assert sent == [("tg", "a"), ("wa", "callmebot")]
    import pytest
    with pytest.raises(ValueError):
        notify.send("c", {"delivery": {"channel": "sms"}})


def test_missing_env_var_gives_clear_message(monkeypatch):
    import pytest
    from agent import notify
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(SystemExit) as e:
        notify.telegram_find_chats()
    assert "TELEGRAM_BOT_TOKEN" in str(e.value)


def test_shopee_fetch_downloads_with_progress(monkeypatch):
    from agent.run import category_of
    from agent.sources import shopee
    data = (ROOT / "tests/fixtures/shopee_feed.csv").read_bytes()

    class FakeResp:
        headers = {"Content-Length": str(len(data))}
        def raise_for_status(self): pass
        def iter_content(self, n): yield data[:100]; yield data[100:]
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(shopee.requests, "get", lambda *a, **k: FakeResp())
    msgs = []
    offers = list(shopee.fetch("http://x", category_of(CFG), RULES["sources"]["shopee"], progress=msgs.append))
    assert len(offers) == 3
    assert any("download concluído" in m for m in msgs) and any("leitura concluída" in m for m in msgs)


def test_vram_filter_and_explanations():
    assert filters.match_gpu("Placa de Vídeo RTX 3050 6GB GDDR6", G) is None
    assert filters.match_gpu("Placa de Vídeo RTX 3050 8GB GDDR6", G)[0] == "rtx 3050"
    assert filters.match_gpu("Placa de Vídeo RTX 3050 6GD6, 6GB", G) is None
    assert filters.explain_gpu("RTX 3050 6GB", G)[1].startswith("VRAM de 6GB")
    assert filters.explain_gpu("RTX 5080 16GB", G)[1] == "RTX 5080 consome mais do que a fonte aguenta"
    assert filters.explain_gpu("Mouse gamer", G)[1] == "modelo fora do catálogo"
    assert filters.explain_ssd("SSD Genérico 1TB NVMe", S)[1] == "marca fora da lista de confiáveis"
    assert filters.explain_ssd("SSD Kingston 512GB NVMe", S)[1].startswith("não é de 1TB") or "excluída" in filters.explain_ssd("SSD Kingston 512GB NVMe", S)[1]


def test_shopee_diagnose_counts_reasons():
    from agent.sources import shopee
    with open(ROOT / "tests/fixtures/shopee_feed.csv", encoding="utf-8", newline="") as fh:
        total, stats, samples = shopee.diagnose(fh, G, S, RULES["sources"]["shopee"])
    assert total == 6
    assert stats[("gpu", "APROVADO")] == 2 and stats[("ssd", "APROVADO")] == 1
    assert stats[("ssd", "loja com nota abaixo de 4.5")] == 1
    assert any("excluída" in r for (k, r) in stats if k == "gpu")          # a placa usada


def test_diagnose_hints_use_whole_words():
    from agent.sources import shopee
    n = filters.norm
    assert not shopee.SSD_HINT.search(n("Atuador Marcha Lenta Ford Ka Zetec Rocam 2005 2006"))
    assert shopee.SSD_HINT.search(n("SSD Kingston NV3 1TB M.2 NVMe"))
    assert shopee.GPU_HINT.search(n("Placa de Vídeo RTX4060 8GB"))
    assert not shopee.GPU_HINT.search(n("Camiseta Max Rxsport"))


def test_psu_upgrade_flag_and_total_cost_ranking():
    from agent import notify
    from agent.models import Offer
    from agent.scoring import rank
    a = filters.classify(Offer("T", "Placa RX 7600 8GB", 1700, "a", "gpu"), G, S)        # cabe na fonte atual
    b = filters.classify(Offer("T", "Placa RTX 4070 Super 12GB", 3300, "b", "gpu"), G, S)  # exige fonte nova
    assert not a.needs_new_psu and a.extra_cost == 0
    assert b.needs_new_psu and b.extra_cost == 400 and b.model_key == "rtx 4070 super"
    ranked = rank([a, b], 5)["gpu"]
    assert b.score == 280 / (3300 + 400) * 1000                  # a comparação já inclui a fonte
    msg = notify.format_message({"gpu": ranked, "ssd": []}, "01/01/2027", 3500, 1000)
    assert "Exige fonte nova (+R$ 400 est.)" in msg and msg.count("Exige fonte nova") == 1


def test_price_drop_alert_uses_history_and_dedups():
    from datetime import date, timedelta
    from agent import alerts, notify
    from agent.history import History
    from agent.models import Offer
    drop = CFG["drop_alert"]
    assert drop == {"percent": 10.0, "categories": ["gpu", "iphone"]}
    h = History(":memory:")
    today = date(2027, 1, 10)
    for i in range(1, 6):                                    # 5 dias de histórico: menor preço R$ 2.000
        h.record([Offer("T", "x", 2000, "u", "gpu", "rtx 5060")], today - timedelta(days=i))
    mk = lambda price, url, cat="gpu", key="rtx 5060": Offer("T", "Placa RTX 5060 8GB", price, url, cat, key)
    offers = [mk(1750, "u1"), mk(1900, "u2"), mk(1700, "u3", "ssd", "ssd:kingston")]
    h.annotate(offers, 30, today)
    assert round(offers[0].discount_vs_history, 3) == 0.125 and offers[0].extra["history_median"] == 2000
    hits = alerts.find(offers, {}, drop)
    assert [o.url for o in hits] == ["u1"]                   # u2: só 5% abaixo; ssd: categoria fora
    msg = notify.format_alert(hits, {}, drop)
    assert "13% abaixo do normal" in msg or "12% abaixo do normal" in msg
    assert "R$ 2.000,00" in msg
    assert len(h.new_alerts(hits)) == 1
    h.mark_alerted(hits, today)
    assert h.new_alerts(hits) == []


def test_drop_alert_without_history_is_silent_and_validated():
    import pytest
    from agent import alerts
    from agent.models import Offer
    o = Offer("T", "RTX 5060", 100, "u", "gpu", "rtx 5060")     # sem histórico: discount_vs_history = 0
    assert alerts.find([o], {}, {"percent": 10.0, "categories": ["gpu"]}) == []
    bad = {**PROFILE, "alerts": {"drop": {"percent": 0}}}
    with pytest.raises(ValueError):
        profile.build(RULES, bad)


def test_shopee_pix_estimate():
    import io
    from agent.sources import shopee
    csv_text = "title,price,sale_price,condition,shop_rating,product_link\nPlaca RTX 5060 8GB,3900,3900,new,4.9,https://x/1\n"
    offers = list(shopee.parse(io.StringIO(csv_text), lambda t: "gpu", {"pix_discount_percent": 10}))
    assert offers[0].price == 3510.0 and offers[0].extra["feed_price"] == 3900.0


def test_psu_rules():
    P = CFG["psu"]
    assert filters.match_psu("Fonte ATX 500W 80 Plus Bronze Corsair CV500", P) == ("psu:corsair", 500.0)
    assert filters.match_psu("Fonte 550W 80Plus Bronze Gigabyte P550B", P)[1] == 550.0
    assert filters.match_psu("Fonte ATX 500W Real Corsair", P) is None            # sem 80 Plus
    assert filters.match_psu("Fonte ATX 750W 80 Plus MSI", P) is None             # acima de 650 W
    assert filters.match_psu("Fonte 500W 80 Plus Xyz Generica", P) is None        # marca fora da lista
    assert filters.match_psu("Carregador Fonte 65W Notebook", P) is None


def test_psu_end_to_end(capsys):
    main(["--fixtures", str(Path(__file__).parent / "fixtures")])
    out = capsys.readouterr().out
    assert "🔌" in out and "MLB-21" in out and "MLB-22" in out
    for bad in ("MLB-23", "MLB-24", "MLB-25", "MLB-26", "MLB-27"):
        assert bad not in out


def test_iphone_rules():
    I = CFG["iphone"]
    assert filters.match_iphone("Apple iPhone 15 128GB Preto", I) == ("iphone 15", 100.0)
    assert filters.match_iphone("iPhone 16 Pro Max 256GB", I)[0] == "iphone 16 pro max"
    assert filters.match_iphone("Apple iPhone 16e 128GB", I)[0] == "iphone 16 e"
    assert filters.match_iphone("iPhone 14 128GB", I) is None                  # anterior ao 15
    assert filters.match_iphone("Capa para iPhone 15 Pro", I) is None
    assert filters.match_iphone("iPhone 15 Pro Seminovo", I) is None


def test_iphone_end_to_end(capsys):
    main(["--fixtures", str(Path(__file__).parent / "fixtures")])
    out = capsys.readouterr().out
    assert "📱" in out and "MLB-31" in out and "MLB-37" in out
    for bad in ("MLB-34", "MLB-35", "MLB-36", "MLB-38"):
        assert bad not in out


def test_history_keeps_lowest_price_of_the_day():
    from datetime import date
    from agent.history import History
    from agent.models import Offer
    h = History(":memory:")
    d = date(2027, 1, 1)
    h.record([Offer("T", "x", 2000, "u", "gpu", "rtx 5060")], d)
    h.record([Offer("T", "x", 2300, "u", "gpu", "rtx 5060")], d)     # preço subiu na rodada seguinte
    assert h.db.execute("SELECT min_price FROM prices").fetchone()[0] == 2000
