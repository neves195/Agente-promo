# 🖥️ PC Deal Agent

> Um agente que procura as melhores ofertas de peças de computador, **só entre as que cabem no seu PC**, e avisa você no Telegram ou no WhatsApp.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Licença](https://img.shields.io/badge/licença-MIT-green)
![Status](https://img.shields.io/badge/status-protótipo-yellow)
![Entrega](https://img.shields.io/badge/entrega-Telegram%20%7C%20WhatsApp-26A5E4?logo=telegram&logoColor=white)

## 💡 A ideia

Comprar peça de PC dá trabalho: preço muda todo dia, tem anúncio falso, e nem toda placa de vídeo
funciona com a sua fonte ou cabe no seu gabinete. O **PC Deal Agent** resolve isso em três passos:

1. **Você descreve o seu PC** e o que quer comprar (`profile.yaml`).
2. **O agente busca ofertas** no Mercado Livre e em feeds de comunidades de promoção.
3. **Ele filtra, ranqueia e manda o top 5** no Telegram ou no WhatsApp, todo dia de manhã.

O caso de uso que originou o projeto: trocar a placa de vídeo (até R$ 2.500) e adicionar um SSD NVMe
de 1TB (até R$ 1.000) num PC com Ryzen 5 5600, fonte de 500W e gabinete compacto.

## ✨ O que ele faz

| Recurso | Como funciona |
|---|---|
| **Compatibilidade** | O perfil do PC vira filtro. Fonte de 500W de entrada ⇒ só GPUs de até 165W. Placa-mãe sem slot M.2 ⇒ aceita SSD SATA. |
| **Anti-golpe** | Descarta usados, marcas desconhecidas e preços muito abaixo da mediana do grupo (ex.: RTX 4060 por R$ 700). |
| **Ranking de custo-benefício** | GPU: desempenho por real. SSD: preço por TB. Frete grátis e loja oficial dão bônus. |
| **Histórico de preços** | Guarda o menor preço por modelo por dia e premia quem está abaixo da mediana dos últimos 30 dias (desconto de verdade, não "de/por" inflado). |
| **Várias fontes** | API do Mercado Livre + feeds RSS/Atom de comunidades de promoção. |
| **Entrega** | Telegram (padrão) ou WhatsApp (CallMeBot ou Twilio), com agendamento diário via GitHub Actions. |

### Exemplo de mensagem

```
🔥 Ofertas do dia – 05/12/2026

🎮 Placas de vídeo (até R$ 2.500)
1. R$ 1.599,00 – Placa de Video RX 7600 8GB PowerColor
https://...
2. R$ 1.899,90 (12% abaixo do normal) – Gigabyte GeForce RTX 4060 Eagle OC 8GB
https://...

💾 SSD 1TB (até R$ 1.000)
1. R$ 359,00 – SSD Lexar NM620 1TB M.2 NVMe
https://...
```

## 🚀 Começando

```bash
git clone https://github.com/neves195/Agente-promo.git
cd Agente-promo
pip install -r requirements.txt
python -m pytest -q                              # testes
python -m agent.run --fixtures tests/fixtures    # demonstração offline, com dados de exemplo
```

Com acesso à internet:

```bash
python -m agent.run --dry-run   # busca de verdade e só imprime
python -m agent.run             # busca e envia (canal definido em profile.yaml)
```

## ⚙️ Configuração

> **Placas que exigem fonte nova:** se `profile.yaml` tiver o bloco `psu_upgrade` (a fonte que você aceitaria comprar), o agente também mostra placas
> mais fortes que a fonte atual não aguenta, marcadas com "⚠️ Exige fonte nova". O custo estimado da fonte (`est_cost`, valor seu) é somado
> **só na comparação de custo-benefício**; o teto de preço continua valendo para a placa. Apague o bloco para desligar.

| Arquivo | Para quê |
|---|---|
| `profile.yaml` | **O seu PC e o que você quer comprar** (placa-mãe, CPU, fonte, orçamentos). É o que muda de pessoa para pessoa. |
| `config.yaml` | **Regras gerais**: catálogo de GPUs (consumo e desempenho), marcas confiáveis de SSD, lojas, pontuação. |

Segredos ficam **só em variáveis de ambiente** (ou nos *Secrets* do GitHub), nunca nos arquivos:

| Variável | Uso |
|---|---|
| `ML_CLIENT_ID`, `ML_CLIENT_SECRET` | App do Mercado Livre (a busca costuma exigir token) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Entrega pelo Telegram (grátis) |
| `SHOPEE_FEED_URL` | Link do feed de produtos da Shopee (identifica a sua conta de afiliado) |
| `WHATSAPP_PHONE`, `CALLMEBOT_APIKEY` | WhatsApp via CallMeBot (grátis, uso pessoal) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM` | Alternativa mais estável (`provider: twilio`) |

### Feeds de promoções

```bash
python -m agent.run --discover https://<site-da-comunidade>   # lista os feeds RSS da página
python -m agent.run --check-feeds                             # testa os feeds do config.yaml
```

Cole as URLs em `sources.rss.feeds` e ligue `enabled: true`.

### Telegram (canal padrão)
1. No Telegram, abra o **@BotFather**, mande `/newbot`, escolha um nome e um usuário terminado em `bot`. Ele devolve o **token** (guarde em segredo).
2. Abra o seu bot (link `t.me/seu_bot`), toque em **Iniciar** e mande um "oi".
3. No terminal: `TELEGRAM_BOT_TOKEN` na variável de ambiente e `python -m agent.run --telegram-chat` mostra o seu `TELEGRAM_CHAT_ID`.
4. Defina também `TELEGRAM_CHAT_ID` e rode `python -m agent.run --test-send`.
5. No GitHub, cadastre `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` como Secrets.

O canal é escolhido em `profile.yaml` (`delivery.channel: telegram` ou `whatsapp`). Erros do Telegram nunca mostram o token.

### WhatsApp (CallMeBot)
1. Salve o número do bot nos contatos e mande a ele **exatamente** `I allow callmebot to send me messages` (confira o número atual em callmebot.com).
2. Ele responde com a sua chave (*apikey*). Se não chegar em ~2 minutos, tente de novo depois de 24h.
3. Teste: `WHATSAPP_PHONE` (com DDD, ex.: `11999999999`) e `CALLMEBOT_APIKEY` nas variáveis de ambiente, depois `python -m agent.run --test-send` (com `delivery.channel: whatsapp`).
4. Para o agendamento diário, cadastre os dois como Secrets do GitHub.
O CallMeBot gratuito é só para uso pessoal.

### Shopee (feed de afiliados)
No painel de afiliados da Shopee: **Criativo → Feed de produto → "Shopee Oficial BR" → Ver Link**. Esse link identifica a sua conta,
então ele fica **só** na variável de ambiente `SHOPEE_FEED_URL` (no GitHub: *Settings → Secrets and variables → Actions*), nunca em arquivos.

```powershell
$env:SHOPEE_FEED_URL="cole_o_link_aqui"
python -m agent.run --dry-run
```

O feed é um CSV de ~190 MB atualizado todo dia. O agente lê em streaming e filtra por título (GPU/SSD), produto novo e nota da loja
(`min_shop_rating` em `config.yaml`). Anúncios de fora do país (`cb_option`) são marcados como internacionais.
Por padrão os links são os normais do produto; `use_affiliate_links: true` troca pelos links curtos de afiliado.
Se uma fonte falhar (ex.: 403), o agente avisa no stderr e continua com as outras.

#### Por que um produto foi recusado?
```powershell
python -m agent.run --diagnose-shopee
```
Baixa o feed e mostra, para placas de vídeo e SSD, quantos produtos foram aprovados e **o motivo de cada recusa** (marca fora da lista,
VRAM abaixo do mínimo, preço fora da faixa, loja com nota baixa...), com exemplos. Útil para ajustar os filtros em vez de adivinhar.

`min_vram_gb` (em `profile.yaml`) descarta placas com pouca memória de vídeo; o padrão é 8.

### Alertas de queda de preço
Em `profile.yaml`, `alerts.drop`: o agente guarda o **menor preço de cada modelo por dia** e avisa quando uma oferta nova estiver
`percent`% (ou mais) abaixo da **mediana dos últimos 30 dias**.

```yaml
alerts:
  drop:
    percent: 10
    categories: [gpu]    # gpu | ssd
```

- Precisa de **pelo menos 3 dias de histórico** do modelo; antes disso só valem os preços-alvo.
- O histórico mistura as fontes (o menor preço entre todas as ofertas aprovadas do dia).
- Cada anúncio só avisa uma vez, a não ser que o preço caia ainda mais. A mensagem mostra a queda e o preço normal.

### Alertas de preço-alvo
Em `profile.yaml`, seção `alerts.targets`, defina o preço (R$) que você considera uma boa compra por modelo:

```yaml
alerts:
  targets:
    "rtx 5060": 2400
    "rtx 5050": 1900
```

Quando uma oferta que passou nos filtros chega nesse valor, o agente manda uma mensagem **separada** de alerta, antes do resumo do dia.
Cada anúncio só gera alerta uma vez, a não ser que o preço caia ainda mais. Anúncios internacionais vêm com um aviso
para conferir imposto, prazo e garantia. Também vale a chave `"ssd"` para qualquer SSD aprovado.
Modelos que não cabem na fonte do perfil são rejeitados na configuração.

### Agendamento diário

O workflow `.github/workflows/daily.yml` roda todo dia às 08h (Brasília). Basta cadastrar os segredos
acima em *Settings → Secrets and variables → Actions*.

## 🗂️ Estrutura

```
agent/
  profile.py     perfil do PC + regras  ⇒ filtros efetivos
  filters.py     compatibilidade e anti-golpe
  scoring.py     ranking de custo-benefício
  history.py     histórico de preços (SQLite)
  notify.py      mensagem e envio (Telegram / WhatsApp)
  run.py         ponto de entrada (CLI)
  sources/       mercadolivre.py, rss.py
tests/           testes e dados de exemplo
profile.yaml     o seu PC
config.yaml      regras gerais
```

## 🧭 Status e próximos passos

Este é um **protótipo**. Filtros, ranking, perfil e leitura de feeds estão cobertos por testes com dados de exemplo.

- [ ] Validar a busca real no Mercado Livre (ainda não testada contra a API)
- [ ] Configurar feeds de comunidades de promoção
- [ ] Mais lojas (KaBuM, Pichau, Terabyte, Amazon): exigem cuidado, pois bloqueiam bots
- [ ] Mais categorias de peças (RAM, processador, fonte, placa-mãe)
- [ ] Verificar o tamanho da placa de vídeo contra o gabinete
- [ ] **Versão multiusuário:** cada pessoa descreve seu PC em texto livre e um agente com Claude monta o perfil; entrega por Telegram ou WhatsApp Business

## ⚠️ Avisos

- O projeto **não vende nada** e não garante preço, estoque nem compatibilidade: confira sempre na página da loja.
- Os números de desempenho das placas em `config.yaml` são **estimativas aproximadas**.
- Respeite os termos de uso das lojas. Prefira APIs oficiais e feeds a *scraping*.
- Se um dia houver links de afiliado, isso deve ser informado ao usuário de forma clara.

## 📄 Licença

[MIT](LICENSE): você pode usar, copiar, modificar e distribuir, mantendo o aviso de copyright.
