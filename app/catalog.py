"""Catálogo estático do jogo: matérias-primas, empresas, máquinas, nichos, peças e modelos.

Tudo aqui é dado fixo (não vai para o banco). Os modelos de produto são gerados a partir
das definições de peça, com chave estável no formato "<peca>:<categoria>:<indice>".
"""
from __future__ import annotations

from dataclasses import dataclass, field

CATEGORIES = ["basico", "executivo", "esportivo"]
CATEGORY_LABEL = {"basico": "Básico", "executivo": "Executivo", "esportivo": "Esportivo"}
CATEGORY_MIN_TIER = {"basico": 1, "executivo": 2, "esportivo": 3}
CATEGORY_BASE_ATTR = {"basico": 72.0, "executivo": 86.0, "esportivo": 97.0}
CATEGORY_VALUE_MULT = {"basico": 1.0, "executivo": 1.35, "esportivo": 1.8}
# Demanda base (pedidos/dia) de um modelo com trabalho = 1, por categoria
CATEGORY_DEMAND = {"basico": 11.5, "executivo": 5.75, "esportivo": 2.3}

# ---------------------------------------------------------------- matérias-primas
MATERIALS: dict[str, dict] = {
    "aco": {"name": "Aço", "unit": "kg", "base_price": 16.0},
    "ferro": {"name": "Ferro fundido", "unit": "kg", "base_price": 10.0},
    "aluminio": {"name": "Alumínio", "unit": "kg", "base_price": 28.0},
    "cobre": {"name": "Cobre", "unit": "kg", "base_price": 44.0},
    "borracha": {"name": "Borracha", "unit": "kg", "base_price": 12.0},
    "vidro": {"name": "Vidro", "unit": "kg", "base_price": 18.0},
    "polimero": {"name": "Polímeros", "unit": "kg", "base_price": 14.0},
    "eletronico": {"name": "Componentes eletrônicos", "unit": "un", "base_price": 70.0},
}

# Oligopólio: cada material é vendido por 2 empresas. A líder (markup 1.00) vende mais barato, mas entrega
# devagar; a outra cobra ~10–12% a mais e entrega no dia seguinte. Pagar mais compra tempo.
LEAD_CHEAP = 3
LEAD_FAST = 1
SUPPLIERS: dict[str, dict] = {
    "sidernova": {
        "name": "SiderNova",
        "slogan": "Aço que move o país",
        "color": "#2563eb",
        "materials": {"aco": 1.00, "ferro": 1.00, "aluminio": 1.10, "vidro": 1.12},
    },
    "metalprime": {
        "name": "MetalPrime",
        "slogan": "Metais nobres, entrega pontual",
        "color": "#dc2626",
        "materials": {"aluminio": 1.00, "cobre": 1.00, "aco": 1.10, "ferro": 1.12},
    },
    "polimax": {
        "name": "Polimax",
        "slogan": "Polímeros, borrachas e vidros técnicos",
        "color": "#16a34a",
        "materials": {"borracha": 1.00, "polimero": 1.00, "vidro": 1.00, "eletronico": 1.12},
    },
    "electrobase": {
        "name": "ElectroBase",
        "slogan": "Componentes para a mobilidade do futuro",
        "color": "#9333ea",
        "materials": {"eletronico": 1.00, "cobre": 1.10, "polimero": 1.11, "borracha": 1.10},
    },
}


def material_sellers(material: str) -> list[str]:
    return [sid for sid, s in SUPPLIERS.items() if material in s["materials"]]


def material_leader(material: str) -> str:
    """Empresa com markup 1.00 é a líder; as demais seguem o preço dela."""
    for sid, s in SUPPLIERS.items():
        if s["materials"].get(material) == 1.00:
            return sid
    return material_sellers(material)[0]


def lead_days(supplier: str, material: str) -> int:
    """Dias até o caminhão chegar: a líder (mais barata) demora mais."""
    return LEAD_CHEAP if material_leader(material) == supplier else LEAD_FAST


AUTOMAKERS: dict[str, dict] = {
    "veltra": {"name": "Veltra", "focus": "basico"},
    "kamura": {"name": "Kamura", "focus": "basico"},
    "aurion": {"name": "Aurion Motors", "focus": "executivo"},
    "lince": {"name": "Lince Automóveis", "focus": "executivo"},
    "stratos": {"name": "Stratos Racing", "focus": "esportivo"},
}

CARRIERS: dict[str, dict] = {
    "expressa": {"name": "TransJá Expressa", "min_days": 1, "max_days": 2, "fixed": 60.0, "pct": 0.04},
    "economica": {"name": "RodoLento Econômica", "min_days": 4, "max_days": 7, "fixed": 20.0, "pct": 0.012},
}

# ---------------------------------------------------------------- máquinas
MACHINE_TYPES: dict[str, dict] = {
    "fundicao": {"name": "Fundição", "base_price": 46000, "kw": 22,
                 "description": "Derrete metal e despeja em moldes. Faz peças brutas e pesadas de ferro ou alumínio."},
    "usinagem": {"name": "Usinagem CNC", "base_price": 50000, "kw": 15,
                 "description": "Torneia, fresa e retifica metal com precisão. Faz peças que giram ou se encaixam com folga mínima."},
    "estamparia": {"name": "Estamparia", "base_price": 54000, "kw": 25,
                   "description": "Prensa e corta chapas de aço. Faz peças grandes de chapa e discos."},
    "moldagem": {"name": "Moldagem (borracha/polímero/vidro)", "base_price": 42000, "kw": 18,
                 "description": "Molda borracha, plástico e vidro com calor e pressão."},
    "eletronica": {"name": "Bancada Eletrônica", "base_price": 44000, "kw": 6,
                   "description": "Solda circuitos e monta chicotes e módulos eletrônicos."},
    "montagem": {"name": "Linha de Montagem", "base_price": 62000, "kw": 12,
                 "description": "Junta as peças prontas e forma o conjunto completo, que vale mais que as partes."},
}
MACHINE_TIERS: dict[int, dict] = {
    1: {"label": "Padrão", "price_mult": 1.0, "precision": 55.0, "volume": 12.0, "operators": 2, "wear": 1.5, "kw_mult": 1.0},
    2: {"label": "Avançada", "price_mult": 2.6, "precision": 74.0, "volume": 20.0, "operators": 2, "wear": 1.1, "kw_mult": 1.5},
    3: {"label": "Industrial 4.0", "price_mult": 6.0, "precision": 92.0, "volume": 32.0, "operators": 3, "wear": 0.85, "kw_mult": 2.2},
}

# ---------------------------------------------------------------- despesas e banco
ENERGY_TARIFF = 0.62          # R$/kWh
ENERGY_HOURS_RUNNING = 5      # horas de operação por dia de produção
ENERGY_STANDBY = 0.03         # fração da potência consumida parada (24h)
ENERGY_FACILITY_KWH = 12      # iluminação, compressores, escritório (por dia)
MONTHLY_FIXED = {
    "licencas": ("Alvará de funcionamento, licença ambiental e IPTU do galpão", 620.0),
    "loja_online": ("Hospedagem e plataforma da loja online", 120.0),
}
ADMIN_BASE, ADMIN_PER_EMPLOYEE = 320.0, 35.0          # contabilidade, RH e escritório
INSURANCE_BASE, INSURANCE_RATE = 120.0, 0.001       # seguro: base + % do valor das máquinas
LOAN_AMOUNT = 90_000.0
LOAN_RATE = 0.014             # 1,4% ao mês
LOAN_MONTHS = 36


# ---------------------------------------------------------------- pesquisa (P&D)
# Nada vem liberado: cada categoria e cada peça precisa ser pesquisada (custa dinheiro e dias).
CATEGORY_RESEARCH = {
    "basico": {"cost": 12_000.0, "days": 2, "requires": []},
    "executivo": {"cost": 60_000.0, "days": 15, "requires": ["cat:basico"]},
    "esportivo": {"cost": 150_000.0, "days": 30, "requires": ["cat:executivo"]},
}
PART_RESEARCH_BASE, PART_RESEARCH_PER_WORK = 11_000.0, 500.0
ASSEMBLY_RESEARCH_BASE, ASSEMBLY_RESEARCH_PER_COMPONENT = 30_000.0, 4_000.0
ASSEMBLY_RESEARCH_DAYS = 8

CONTRACTS_MIN_REPUTATION = 50.0
SALES_TAX = 0.12  # impostos sobre a venda (descontados quando o cliente paga)


def machine_price(mtype: str, tier: int) -> float:
    return round(MACHINE_TYPES[mtype]["base_price"] * MACHINE_TIERS[tier]["price_mult"], 2)


# ---------------------------------------------------------------- peças
@dataclass
class PartDef:
    key: str
    name: str
    machine: str
    work: float  # unidades de trabalho de máquina por peça
    materials: dict[str, dict[str, float]]  # categoria -> {material: qtd}
    models: dict[str, list[tuple[str, str, int, int, int]]]  # categoria -> [(nome, descrição, dq, dd, dp)]
    components: dict[str, int] = field(default_factory=dict)  # para conjuntos montados
    is_assembly: bool = False


def _p(key, name, machine, work, materials, models, components=None, is_assembly=False) -> PartDef:
    return PartDef(key, name, machine, work, materials, models, components or {}, is_assembly)


PARTS: dict[str, PartDef] = {}


def _reg(*parts: PartDef):
    for p in parts:
        PARTS[p.key] = p


# --- Motores
_reg(
    _p("bloco", "Bloco do motor", "fundicao", 4,
       {"basico": {"ferro": 40}, "executivo": {"aluminio": 25, "ferro": 5}, "esportivo": {"aluminio": 30, "aco": 4}},
       {"basico": [("Bloco 1.0 Três Cilindros", "Econômico e robusto", 0, 5, -5), ("Bloco 1.6 Quatro Cilindros", "Mais fôlego urbano", 0, -2, 3)],
        "executivo": [("Bloco 2.0 Turbo", "Turbo leve e eficiente", 2, -2, 3), ("Bloco 3.0 V6", "Suave e durável", 0, 4, 0)],
        "esportivo": [("Bloco 5.0 V8 Forjado", "Torque brutal", -1, -3, 5), ("Bloco 3.0 Boxer Seis", "Centro de gravidade baixo", 3, 1, 1)]}),
    _p("pistao", "Pistão", "usinagem", 1,
       {"basico": {"aluminio": 2}, "executivo": {"aluminio": 2.5}, "esportivo": {"aluminio": 3, "cobre": 0.2}},
       {"basico": [("Pistão Fundido Padrão", "Padrão de mercado", 0, 3, -2), ("Pistão Baixo Atrito", "Menor consumo", 1, -1, 1)],
        "executivo": [("Pistão Hipereutético", "Liga com silício", 2, 2, 0), ("Pistão com Saia de Grafite", "Saia revestida", 0, 0, 3)],
        "esportivo": [("Pistão Forjado Alta Rotação", "Alta rotação", 0, -2, 5), ("Pistão Forjado Endurance", "Durável em pista", 1, 4, -1)]}),
    _p("cabecote", "Cabeçote", "fundicao", 3,
       {"basico": {"ferro": 15}, "executivo": {"aluminio": 12}, "esportivo": {"aluminio": 14, "cobre": 0.5}},
       {"basico": [("Cabeçote 8 Válvulas", "Simples e confiável", 0, 4, -3), ("Cabeçote 12 Válvulas", "Melhor respiração", 0, 0, 2)],
        "executivo": [("Cabeçote 16V Duplo Comando", "Comando variável", 2, 0, 2), ("Cabeçote 16V Comando Variável", "Eficiência térmica", 1, 3, 0)],
        "esportivo": [("Cabeçote 24V de Corrida", "Dutos polidos", 0, -2, 6), ("Cabeçote 32V Duplo Comando", "Equilíbrio de pista", 2, 1, 2)]}),
    _p("virabrequim", "Virabrequim", "usinagem", 3,
       {"basico": {"aco": 18}, "executivo": {"aco": 20}, "esportivo": {"aco": 22, "cobre": 0.3}},
       {"basico": [("Virabrequim Fundido", "Custo baixo", 0, 2, -2), ("Virabrequim de Ferro Nodular", "Ferro nodular", 1, 3, -1)],
        "executivo": [("Virabrequim Forjado", "Aço forjado", 2, 2, 1), ("Virabrequim Contrapesado", "Contrapesos extras", 0, 0, 3)],
        "esportivo": [("Virabrequim Usinado Inteiriço", "Usinado do tarugo", 2, 0, 4), ("Virabrequim Plano 180°", "Rotação extrema", -1, -2, 6)]}),
    _p("injecao", "Sistema de injeção", "eletronica", 2,
       {"basico": {"eletronico": 3, "polimero": 2, "cobre": 1}, "executivo": {"eletronico": 5, "polimero": 2, "cobre": 1.5},
        "esportivo": {"eletronico": 7, "aluminio": 2, "cobre": 2}},
       {"basico": [("Injeção Multiponto", "Injeção indireta", 0, 3, -2), ("Injeção Flex", "Bicombustível", 1, 0, 0)],
        "executivo": [("Injeção Direta", "Injeção direta", 2, 0, 3), ("Injeção Híbrida", "Direta + indireta", 1, 3, 1)],
        "esportivo": [("Injeção de Alta Pressão", "350 bar", 0, -2, 6), ("Injeção com Borboletas Individuais", "Borboletas individuais", 2, 0, 3)]}),
    _p("motor", "Motor completo", "montagem", 4, {},
       {"basico": [("Motor Urbano 1.0", "Feito para a cidade", 0, 3, -2), ("Motor Flex 1.6", "Versátil", 1, 0, 1)],
        "executivo": [("Motor Turbo 2.0", "Potência e conforto", 2, 0, 2), ("Motor V6 Silencioso", "Silencioso", 1, 3, 0)],
        "esportivo": [("Motor V8 de Pista", "Puro desempenho", 0, -2, 6), ("Motor Boxer GT", "Grand Tourer", 2, 1, 3)]},
       components={"bloco": 1, "pistao": 4, "cabecote": 1, "virabrequim": 1, "injecao": 1}, is_assembly=True),
)

# --- Transmissão
_reg(
    _p("carcaca", "Carcaça da transmissão", "fundicao", 3,
       {"basico": {"ferro": 25}, "executivo": {"aluminio": 18}, "esportivo": {"aluminio": 16, "aco": 3}},
       {"basico": [("Carcaça de Ferro", "Pesada e resistente", 0, 4, -3), ("Carcaça Compacta", "Menor volume", 1, 0, 1)],
        "executivo": [("Carcaça de Alumínio", "Leve", 2, 1, 1), ("Carcaça Acústica", "Menos ruído", 2, 2, -1)],
        "esportivo": [("Carcaça de Magnésio", "Ultraleve", 0, -2, 5), ("Carcaça Reforçada de Pista", "Rigidez máxima", 1, 3, 2)]}),
    _p("engrenagens", "Conjunto de engrenagens", "usinagem", 3,
       {"basico": {"aco": 20}, "executivo": {"aco": 22}, "esportivo": {"aco": 24, "cobre": 0.5}},
       {"basico": [("Engrenagens 5 Marchas Longas", "Relações longas", 0, 3, -1), ("Engrenagens 5 Marchas Curtas", "Arrancada forte", 0, 0, 2)],
        "executivo": [("Engrenagens 6 Marchas Helicoidais", "Silencioso", 2, 2, 0), ("Engrenagens Planetárias 7 Marchas", "Trocas suaves", 1, 0, 3)],
        "esportivo": [("Engrenagens Dog Box 6 Marchas", "Engates instantâneos", -1, -3, 7), ("Engrenagens Sequenciais 8 Marchas", "Pista e rua", 2, 0, 4)]}),
    _p("conversor", "Conversor de torque", "usinagem", 3,
       {"basico": {"aco": 10, "aluminio": 5}, "executivo": {"aco": 10, "aluminio": 6, "eletronico": 1},
        "esportivo": {"aco": 10, "aluminio": 7, "eletronico": 2}},
       {"basico": [("Conversor Clássico", "Clássico", 0, 3, -2), ("Conversor com Bloqueio", "Embreagem de bloqueio", 1, 0, 1)],
        "executivo": [("Conversor Multidisco", "Bloqueio suave", 2, 1, 1), ("Conversor Econômico", "Economia", 1, 3, -1)],
        "esportivo": [("Conversor de Arrancada", "Arrancada", 0, -2, 6), ("Conversor Reforçado", "Alta carga", 2, 2, 2)]}),
    _p("embreagem", "Embreagem", "estamparia", 2,
       {"basico": {"aco": 8, "polimero": 2}, "executivo": {"aco": 8, "polimero": 2, "cobre": 0.5},
        "esportivo": {"aco": 7, "cobre": 1.5, "aluminio": 2}},
       {"basico": [("Embreagem Orgânica", "Pedal leve", 0, 2, -1), ("Embreagem Reforçada", "Uso severo", 0, 4, -2)],
        "executivo": [("Embreagem de Dupla Massa", "Sem vibração", 2, 1, 1), ("Embreagem Autoajustável", "Pouca manutenção", 1, 3, 0)],
        "esportivo": [("Embreagem Cerametálica", "Alto atrito", -1, -2, 6), ("Embreagem Multidisco de Corrida", "Compacta", 2, 0, 4)]}),
    _p("eixo", "Eixo de transmissão", "usinagem", 2,
       {"basico": {"aco": 12}, "executivo": {"aco": 11, "aluminio": 2}, "esportivo": {"aluminio": 6, "aco": 5}},
       {"basico": [("Eixo Maciço", "Simples", 0, 3, -2), ("Eixo Tubular", "Mais leve", 0, 0, 2)],
        "executivo": [("Eixo Bipartido", "Menos vibração", 2, 1, 0), ("Eixo Homocinético", "Suave", 1, 2, 1)],
        "esportivo": [("Eixo de Carbono", "Inércia mínima", 0, -2, 6), ("Eixo de Cromo-Molibdênio", "Resistente", 1, 4, 1)]}),
    _p("transmissao_auto", "Transmissão automática", "montagem", 4, {},
       {"basico": [("Automática 4 Marchas", "Conforto básico", 0, 3, -2), ("Automática CVT", "Continuamente variável", 1, 0, 1)],
        "executivo": [("Automática 8 Marchas Conforto", "Trocas imperceptíveis", 2, 1, 1), ("Dupla Embreagem 7 Marchas", "Dupla embreagem", 1, 0, 3)],
        "esportivo": [("Automática 8 Marchas Sport", "Trocas em 80 ms", 0, -1, 6), ("Automática 9 Marchas GT", "Grand Tourer", 2, 2, 2)]},
       components={"carcaca": 1, "engrenagens": 1, "conversor": 1, "eixo": 1}, is_assembly=True),
    _p("transmissao_manual", "Transmissão manual", "montagem", 4, {},
       {"basico": [("Manual 5 Marchas Popular", "Barata e durável", 0, 4, -2), ("Manual 5 Marchas de Engate Curto", "Engates curtos", 1, 0, 1)],
        "executivo": [("Manual 6 Marchas Estradeira", "Rodoviária", 2, 2, 0), ("Manual 6 Marchas Engate Rápido", "Esportividade leve", 1, 0, 3)],
        "esportivo": [("Manual 6 Marchas de Pista", "Para pista", 0, -2, 6), ("Manual Sequencial de Competição", "Competição", 1, 0, 5)]},
       components={"carcaca": 1, "engrenagens": 1, "embreagem": 1, "eixo": 1}, is_assembly=True),
)

# --- Estrutura
_reg(
    _p("chassi", "Chassi", "estamparia", 5,
       {"basico": {"aco": 120}, "executivo": {"aco": 90, "aluminio": 20}, "esportivo": {"aluminio": 70, "aco": 15}},
       {"basico": [("Chassi Monobloco", "Leve e barato", 0, 2, 0), ("Chassi de Longarinas", "Para cargas", 0, 5, -3)],
        "executivo": [("Chassi de Alta Rigidez", "Aços de alta resistência", 2, 2, 1), ("Chassi Modular", "Plataforma flexível", 1, 1, 2)],
        "esportivo": [("Chassi Tubular de Alumínio", "Tubular em alumínio", 0, -2, 6), ("Chassi Monocoque", "Célula rígida", 2, 1, 4)]}),
    _p("lataria", "Lataria", "estamparia", 4,
       {"basico": {"aco": 80}, "executivo": {"aco": 50, "aluminio": 20}, "esportivo": {"aluminio": 40, "polimero": 20}},
       {"basico": [("Lataria Hatch", "Compacto", 0, 2, 0), ("Lataria Sedã", "Porta-malas grande", 1, 2, -1)],
        "executivo": [("Lataria SUV", "Imponente", 1, 3, -1), ("Lataria Sedã Premium", "Acabamento fino", 3, 0, 1)],
        "esportivo": [("Lataria Cupê de Carbono", "Aerodinâmica", 0, -2, 6), ("Lataria Roadster", "Conversível", 3, -1, 3)]}),
    _p("suspensao", "Suspensão", "usinagem", 3,
       {"basico": {"aco": 30, "borracha": 5}, "executivo": {"aco": 25, "aluminio": 5, "borracha": 4},
        "esportivo": {"aluminio": 14, "aco": 10, "eletronico": 2}},
       {"basico": [("Suspensão McPherson", "Simples", 0, 3, -1), ("Suspensão Eixo de Torção", "Barata", 0, 4, -3)],
        "executivo": [("Suspensão Multibraço", "Conforto", 2, 1, 1), ("Suspensão a Ar", "Altura ajustável", 3, -1, 1)],
        "esportivo": [("Suspensão Coilover", "Regulável", 0, -2, 6), ("Suspensão Ativa Magnética", "Eletrônica", 2, 0, 5)]}),
    _p("conjunto_estrutural", "Conjunto estrutural (carro)", "montagem", 5, {},
       {"basico": [("Compacto Urbano", "Popular", 0, 3, -1), ("Sedã Familiar", "Espaço", 1, 2, -1)],
        "executivo": [("SUV Executivo", "Robusto e confortável", 1, 3, 0), ("Sedã de Luxo", "Refinado", 3, 0, 1)],
        "esportivo": [("Cupê Esportivo", "Rápido", 0, -2, 6), ("Roadster GT", "Conversível", 2, 0, 4)]},
       components={"chassi": 1, "lataria": 1, "suspensao": 1}, is_assembly=True),
)

# --- Sistemas auxiliares
_reg(
    _p("eletrico", "Sistema elétrico", "eletronica", 3,
       {"basico": {"cobre": 15, "eletronico": 6, "polimero": 5}, "executivo": {"cobre": 15, "eletronico": 10, "polimero": 5},
        "esportivo": {"cobre": 14, "eletronico": 14, "polimero": 4}},
       {"basico": [("Elétrica 12V Convencional", "Chicote convencional", 0, 3, -2), ("Elétrica 12V Multiplex", "Menos fios", 1, 0, 1)],
        "executivo": [("Elétrica 48V Híbrida Leve", "Eletrificado", 2, 0, 3), ("Elétrica em Rede Integrada", "Rede integrada", 2, 2, 0)],
        "esportivo": [("Elétrica com Telemetria", "Dados em tempo real", 0, -1, 6), ("Elétrica de Alta Tensão", "Esportivo híbrido", 1, 1, 4)]}),
    _p("freio", "Sistema de freio", "usinagem", 2,
       {"basico": {"ferro": 10, "aco": 4}, "executivo": {"ferro": 10, "aco": 4, "eletronico": 1},
        "esportivo": {"aco": 6, "cobre": 1, "eletronico": 2, "aluminio": 3}},
       {"basico": [("Freio Disco e Tambor", "Tradicional", 0, 4, -3), ("Freio a Disco nas 4 Rodas", "4 discos", 0, 1, 1)],
        "executivo": [("Freio Ventilado com ABS", "Com ABS", 2, 2, 1), ("Freio Eletrônico EBD", "Distribuição eletrônica", 2, 0, 2)],
        "esportivo": [("Freio Carbono-Cerâmico", "Sem fadiga", 1, 2, 5), ("Freio de 6 Pistões", "Pinças fixas", 0, -1, 6)]}),
    _p("rodas", "Roda", "fundicao", 1,
       {"basico": {"aco": 10}, "executivo": {"aluminio": 8}, "esportivo": {"aluminio": 7}},
       {"basico": [("Roda de Aço Aro 14", "Estampada", 0, 4, -3), ("Roda de Aço Aro 15", "Com calota", 1, 2, -1)],
        "executivo": [("Roda de Liga Aro 17", "Diamantada", 3, 0, 1), ("Roda de Liga Aro 18", "Aro grande", 2, -1, 2)],
        "esportivo": [("Roda Forjada Aro 19", "Ultraleve", 1, 0, 5), ("Roda Monoporca Aro 20", "Competição", 0, -2, 6)]}),
    _p("pneus", "Pneu", "moldagem", 1,
       {"basico": {"borracha": 9, "aco": 1}, "executivo": {"borracha": 10, "aco": 1, "polimero": 1},
        "esportivo": {"borracha": 10, "polimero": 2, "aco": 1}},
       {"basico": [("Pneu Touring", "Durável", 0, 5, -3), ("Pneu Econômico", "Baixa resistência", 1, 2, -1)],
        "executivo": [("Pneu Run Flat", "Roda vazio", 1, 3, 0), ("Pneu Silencioso", "Silencioso", 3, 1, 0)],
        "esportivo": [("Pneu Semi-Slick", "Aderência", 0, -4, 7), ("Pneu Ultra Performance", "Ultra alta performance", 1, 0, 5)]}),
    _p("vidros", "Jogo de vidros", "moldagem", 2,
       {"basico": {"vidro": 25}, "executivo": {"vidro": 28, "polimero": 2}, "esportivo": {"vidro": 18, "polimero": 6}},
       {"basico": [("Vidros Temperados", "Padrão", 0, 3, -1), ("Vidros Verdes Atérmicos", "Menos calor", 1, 1, 0)],
        "executivo": [("Vidros Laminados Acústicos", "Silencioso", 3, 2, -1), ("Vidros com Teto Panorâmico", "Vista ampla", 2, 0, 1)],
        "esportivo": [("Vidros de Policarbonato", "Leve", 0, -2, 6), ("Vidros com Projeção Head-up", "Projeção no para-brisa", 2, 0, 4)]}),
    _p("tanque", "Tanque de combustível", "moldagem", 1,
       {"basico": {"polimero": 12}, "executivo": {"polimero": 12, "aco": 2}, "esportivo": {"aluminio": 6, "polimero": 6}},
       {"basico": [("Tanque Plástico 45L", "Polietileno", 0, 4, -2), ("Tanque Plástico 55L", "Mais autonomia", 0, 2, 0)],
        "executivo": [("Tanque Multicamada", "Baixa emissão", 2, 2, 0), ("Tanque Sela 70L", "Tração integral", 1, 2, 1)],
        "esportivo": [("Tanque Célula de Segurança", "Segurança de pista", 1, 2, 4), ("Tanque de Alumínio Leve", "Baixo peso", 0, -1, 5)]}),
    _p("kit_auxiliar", "Kit de sistemas auxiliares (carro)", "montagem", 5, {},
       {"basico": [("Kit Urbano", "Essencial", 0, 3, -1), ("Kit Econômico", "Baixo custo", 0, 2, 0)],
        "executivo": [("Kit Conforto", "Silêncio e conforto", 3, 1, 0), ("Kit Tecnologia", "Assistências", 2, 0, 2)],
        "esportivo": [("Kit Track", "Pista", 0, -2, 6), ("Kit GT", "Grand Tourer", 2, 1, 4)]},
       components={"eletrico": 1, "freio": 1, "rodas": 4, "pneus": 4, "vidros": 1, "tanque": 1}, is_assembly=True),
)

NICHES: dict[str, dict] = {
    "motores": {
        "name": "Motores", "icon": "⚙️",
        "description": "Bloco, pistões, cabeçote, virabrequim e injeção. Monte motores completos.",
        "parts": ["bloco", "pistao", "cabecote", "virabrequim", "injecao", "motor"],
        "tutorial_part": "pistao",
        "start_machines": ["usinagem", "fundicao"],
        "start_materials": {"aluminio": 300, "ferro": 600, "aco": 300},
    },
    "transmissao": {
        "name": "Transmissão", "icon": "🔩",
        "description": "Carcaça, engrenagens, conversor de torque ou embreagem e eixo. Transmissões automáticas e manuais.",
        "parts": ["carcaca", "engrenagens", "conversor", "embreagem", "eixo", "transmissao_auto", "transmissao_manual"],
        "tutorial_part": "eixo",
        "start_machines": ["usinagem", "fundicao"],
        "start_materials": {"aco": 800, "ferro": 400, "aluminio": 200},
    },
    "estrutura": {
        "name": "Estrutura", "icon": "🚗",
        "description": "Chassi, lataria e suspensão. Monte o conjunto estrutural do carro.",
        "parts": ["chassi", "lataria", "suspensao", "conjunto_estrutural"],
        "tutorial_part": "suspensao",
        "start_machines": ["estamparia", "usinagem"],
        "start_materials": {"aco": 1500, "borracha": 100},
    },
    "auxiliares": {
        "name": "Sistemas auxiliares", "icon": "🔌",
        "description": "Elétrica, freios, rodas, pneus, vidros e tanque. Monte o kit auxiliar do carro.",
        "parts": ["eletrico", "freio", "rodas", "pneus", "vidros", "tanque", "kit_auxiliar"],
        "tutorial_part": "freio",
        "start_machines": ["usinagem", "moldagem"],
        "start_materials": {"borracha": 400, "polimero": 300, "vidro": 300, "aco": 200, "ferro": 200},
    },
}



# ---------------------------------------------------------------- variações entre modelos
# Cada modelo gasta uma quantidade diferente de matéria-prima (e de tempo de máquina):
# um bloco 1.6 leva mais metal que um 1.0. Ordem: [basico0, basico1, executivo0, executivo1, esportivo0, esportivo1]
MODEL_SCALE: dict[str, list[float]] = {
    "bloco": [1.0, 1.35, 1.0, 1.3, 1.3, 1.0],
    "pistao": [1.0, 1.1, 1.0, 1.1, 1.05, 1.0],
    "cabecote": [1.0, 1.2, 1.0, 1.1, 1.15, 1.25],
    "virabrequim": [1.0, 1.1, 1.0, 1.15, 1.1, 1.0],
    "injecao": [1.0, 1.2, 1.0, 1.25, 1.1, 1.2],
    "carcaca": [1.0, 0.9, 1.0, 1.15, 0.9, 1.15],
    "engrenagens": [1.0, 1.1, 1.0, 1.25, 1.0, 1.25],
    "conversor": [1.0, 1.1, 1.15, 1.0, 1.0, 1.2],
    "embreagem": [1.0, 1.2, 1.15, 1.1, 1.0, 1.2],
    "eixo": [1.0, 0.9, 1.15, 1.1, 0.9, 1.15],
    "chassi": [1.0, 1.25, 1.0, 1.1, 1.0, 1.15],
    "lataria": [1.0, 1.15, 1.25, 1.1, 1.0, 0.95],
    "suspensao": [1.0, 0.85, 1.0, 1.2, 1.0, 1.25],
    "eletrico": [1.0, 1.15, 1.2, 1.1, 1.1, 1.25],
    "freio": [1.0, 1.2, 1.0, 1.15, 1.1, 1.2],
    "rodas": [1.0, 1.1, 1.0, 1.1, 1.0, 1.1],
    "pneus": [1.0, 0.95, 1.1, 1.0, 1.0, 1.05],
    "vidros": [1.0, 1.1, 1.0, 1.3, 1.0, 1.15],
    "tanque": [1.0, 1.2, 1.0, 1.3, 1.1, 1.0],
}

# Conjuntos: quantas peças de cada tipo cada modelo usa (sobrepõe a receita base da peça).
# Ex.: o Motor Urbano 1.0 tem 3 cilindros (3 pistões); o V8 tem 8 pistões e 2 cabeçotes.
ASSEMBLY_COMPONENTS: dict[str, list[dict[str, int]]] = {
    "motor": [{"pistao": 3}, {"pistao": 4}, {"pistao": 4}, {"pistao": 6, "cabecote": 2},
              {"pistao": 8, "cabecote": 2}, {"pistao": 6, "cabecote": 2}],
    "transmissao_auto": [{}, {"eixo": 2}, {"engrenagens": 2}, {"engrenagens": 2, "eixo": 2},
                         {"engrenagens": 2}, {"engrenagens": 2, "eixo": 2}],
    "transmissao_manual": [{}, {"eixo": 2}, {"engrenagens": 2}, {"engrenagens": 2, "eixo": 2},
                           {"engrenagens": 2, "embreagem": 2}, {"engrenagens": 2, "eixo": 2}],
    "conjunto_estrutural": [{"suspensao": 2}, {"suspensao": 4}, {"suspensao": 4}, {"suspensao": 2},
                            {"suspensao": 4}, {"suspensao": 2}],
    "kit_auxiliar": [{"rodas": 5, "pneus": 5}, {}, {"rodas": 5, "pneus": 5},
                     {"eletrico": 2, "rodas": 5, "pneus": 5}, {"freio": 2}, {"eletrico": 2, "rodas": 5, "pneus": 5}],
}


def _variant(part: str, cat: str, idx: int) -> int:
    return CATEGORIES.index(cat) * 2 + idx

# ---------------------------------------------------------------- modelos de produto
@dataclass
class ProductModel:
    key: str
    part: str
    category: str
    name: str
    description: str
    base_quality: float
    base_durability: float
    base_performance: float
    base_value: float
    work: float
    machine: str
    materials: dict[str, float]
    components: dict[str, int]
    is_assembly: bool
    base_demand: float


def _material_cost(mats: dict[str, float]) -> float:
    return sum(MATERIALS[m]["base_price"] * q for m, q in mats.items())


def _build_models() -> dict[str, ProductModel]:
    out: dict[str, ProductModel] = {}
    # primeiro as peças simples (o valor dos conjuntos depende delas)
    ordered = sorted(PARTS.values(), key=lambda p: p.is_assembly)
    for part in ordered:
        for cat in CATEGORIES:
            for idx, (name, desc, dq, dd, dp) in enumerate(part.models[cat]):
                base = CATEGORY_BASE_ATTR[cat]
                v = _variant(part.key, cat, idx)
                if part.is_assembly:
                    comps = {**part.components, **ASSEMBLY_COMPONENTS.get(part.key, [{}] * 6)[v]}
                    comp_value = sum(out[f"{c}:{cat}:0"].base_value * qty for c, qty in comps.items())
                    work = round(part.work * (sum(comps.values()) / sum(part.components.values())) ** 0.5, 2)
                    value = comp_value * 1.15 + work * 60
                    demand = {"basico": 1.5, "executivo": 0.8, "esportivo": 0.35}[cat]
                    mats: dict[str, float] = {}
                else:
                    comps = {}
                    scale = MODEL_SCALE.get(part.key, [1.0] * 6)[v]
                    mats = {m: round(q * scale, 2) for m, q in part.materials[cat].items()}
                    work = round(part.work * (1 + (scale - 1) * 0.5), 2)
                    # material ~35–45% do preço de venda; o resto paga máquina, equipe, frete e imposto
                    value = (_material_cost(mats) * 1.75 + work * 110) * CATEGORY_VALUE_MULT[cat]
                    demand = CATEGORY_DEMAND[cat] / part.work / 2  # dividido entre os 2 modelos
                key = f"{part.key}:{cat}:{idx}"
                out[key] = ProductModel(
                    key=key, part=part.key, category=cat, name=name, description=desc,
                    base_quality=min(100, base + dq), base_durability=min(100, base + dd),
                    base_performance=min(100, base + dp),
                    base_value=round(value * (1 + 0.02 * (dq + dd + dp) / 3), 2),
                    work=work, machine=part.machine, materials=mats,
                    components=comps, is_assembly=part.is_assembly,
                    base_demand=round(demand, 3),
                )
    return out


PRODUCT_MODELS: dict[str, ProductModel] = _build_models()


def niche_models(niche: str) -> list[ProductModel]:
    parts = NICHES[niche]["parts"]
    return [m for m in PRODUCT_MODELS.values() if m.part in parts]


FIRST_NAMES = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fábio", "Gabriela", "Heitor", "Isabela", "João",
               "Karen", "Lucas", "Marina", "Nelson", "Olívia", "Paulo", "Renata", "Sérgio", "Tatiane", "Vinícius",
               "Yara", "Wagner", "Beatriz", "Caio", "Débora", "Eduardo", "Fernanda", "Gustavo", "Helena", "Igor"]
LAST_NAMES = ["Silva", "Souza", "Oliveira", "Santos", "Lima", "Pereira", "Costa", "Rodrigues", "Almeida", "Nunes",
              "Carvalho", "Gomes", "Ribeiro", "Martins", "Rocha", "Barbosa", "Teixeira", "Moura", "Cardoso", "Freitas"]
