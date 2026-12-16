# AutoMarket — backend

API e motor do AutoMarket, um tycoon single-player de manufatura automotiva. O frontend fica no repositório [automarket_front](https://github.com/LayonChss/automarket_front).

**Stack:** Python + FastAPI + SQLAlchemy + SQLite.

## Como rodar

Na primeira vez:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

Depois:

```powershell
.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload
```

Testes: `.venv\Scripts\python -m pytest`

## Como o tempo funciona

O servidor é a autoridade. A cada 10 s (em 1x) passa 1 dia de jogo; em 2x e 4x, mais rápido. O jogo começa pausado. O tempo só corre enquanto a página estiver aberta, e o save fica no `automarket.db`.

Variáveis de ambiente (todas opcionais): `AUTOMARKET_TICK_SECONDS` (duração do dia em 1x, padrão 10), `AUTOMARKET_DB` (caminho do banco) e `AUTOMARKET_NO_LOOP=1` (desliga o relógio, para testes).

## Estrutura

```
app/
  catalog.py          dados fixos: materiais, empresas, máquinas, nichos, peças e modelos
  models.py           tabelas SQLite
  engine/formulas.py  fórmulas de balanceamento (qualidade, demanda, defeitos, custos)
  engine/market.py    oligopólio e valores de mercado
  engine/store.py     loja online: demanda, pedidos, transportadoras
  engine/factory.py   produção, montagem, máquinas e pessoal
  engine/contracts.py fornecedores, montadoras e penalidades
  engine/tick.py      ordem de processamento de cada dia + novo jogo
  engine/finance.py   relatórios
  routers/            API REST (/api/...)
  state.py            save ativo, trava e loop de ticks
```

## Regras principais

- **Qualidade/durabilidade/desempenho**: dependem da precisão da máquina (que cai com o desgaste) e das habilidades da equipe. Especialização técnica dá precisão, eficiência operacional dá velocidade e controle de qualidade reduz defeitos.
- **Categorias**: a Executiva exige máquina nível 2+ e a Esportiva exige nível 3.
- **Loja**: pedidos/dia = demanda base × (0,35 + 0,65·√(reputação/50)) × e^(−4·(preço/valor de mercado − 1)). O pedido precisa ser despachado em 5 dias e entregue em 9; o cliente paga na entrega. Compras de matéria-prima chegam de caminhão em 1 a 3 dias, conforme a fornecedora. A produção avança continuamente ao longo do dia. Escolha a transportadora Expressa (1–2 dias, cara) ou a Econômica (4–7 dias, barata).
- **Contratos com fornecedores**: volume fixo mensal com 8–20% de desconto. Romper custa 30% do restante.
- **Contratos com montadoras**: cota por período e mínimos de atributos. Cada unidade faltante custa 50% do preço, e romper o contrato custa 25% do restante e −8 de reputação.
- **Início**: galpão vazio, reputação zero e um empréstimo de R$ 90.000 (1,4% ao mês, 36 parcelas fixas de ~R$ 3.200). O empréstimo pode ser quitado a qualquer momento em Finanças › Despesas.
- **Contas mensais** (a cada 30 dias): salários, energia (pelo consumo das máquinas), licenças e IPTU, seguro, contabilidade, plataforma da loja e a parcela do banco. Saldo negativo paga juros de 0,2% ao dia, e abaixo de −R$ 50.000 a empresa vai à falência.
- **Tutorial**: guiado pela Dona Célia, com objetivos verificados no servidor (`GET /api/tutorial`): contratar, comprar máquina, comprar insumos, produzir, anunciar e despachar um pedido.
