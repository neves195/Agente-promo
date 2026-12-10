from dataclasses import dataclass, field


@dataclass
class Offer:
    source: str
    title: str
    price: float
    url: str
    category: str = ""          # "gpu" | "ssd"
    model_key: str = ""         # ex.: "rtx 4060" ou "ssd:kingston"
    perf: float = 0.0           # desempenho relativo (só GPU)
    free_shipping: bool = False
    official_store: bool = False
    needs_new_psu: bool = False   # só cabe se você trocar a fonte (ver psu_upgrade no profile.yaml)
    extra_cost: float = 0.0       # custo estimado da fonte nova, somado só na comparação
    international: bool = False   # importado: pode ter imposto extra e sem garantia no Brasil
    extra: dict = field(default_factory=dict)
    discount_vs_history: float = 0.0   # 0.15 = 15% abaixo da mediana recente
    score: float = 0.0
