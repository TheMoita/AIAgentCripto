# Arquitetura do Sistema — AIAgentCripto

Sistema pessoal de trading de criptomoedas com agente de IA, desenhado com separação estrita de responsabilidades, validação determinística de risco e execução exclusiva no mercado Spot.

---

## 1. Estrutura de Pastas

```text
AIAgentCripto/
├── ARCHITECTURE.md                 # Este documento de arquitetura e regras
├── README.md
├── .gitignore
├── backend/                        # API FastAPI, SQLAlchemy + Alembic (SQLite), motor de risco e ccxt
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── .env.example
│   ├── alembic.ini                 # Configuração Alembic (render_as_batch para SQLite)
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 0001_initial_schema.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── auth.py                 # Autenticação X-API-Key / Bearer Token para clientes FastAPI
│   │   ├── config.py               # Configuração e bloqueio de arranque (PAPER/TESTNET + SPOT)
│   │   ├── models.py               # Schemas Pydantic estritos (JSON estrito, sem campos extra)
│   │   ├── risk_engine.py          # Motor de risco determinístico (risk_engine.py)
│   │   ├── main.py                 # Aplicação FastAPI (/health, /api/v1/config, /api/v1/risk/evaluate)
│   │   └── db/
│   │       ├── __init__.py
│   │       ├── base.py             # Base DeclarativeBase (SQLAlchemy 2.0)
│   │       ├── models.py           # Tabelas portáveis SQLite -> PostgreSQL
│   │       └── session.py          # Engine (PRAGMA foreign_keys=ON em SQLite) e sessionmaker
│   └── tests/
│       ├── __init__.py
│       ├── test_risk_engine.py     # Testes unitários do risk_engine, auth e FastAPI
│       └── test_database.py        # Testes Alembic (upgrade/downgrade) e constraints SQLite
└── app/                            # Futuro painel de controlo Flutter (apenas UI; Fase posterior)
    └── .gitkeep
```

---

## 2. Regras Rígidas de Arquitetura

Estas 4 regras são invariantes do sistema e são aplicadas tanto no código Python como nas restrições (`CHECK`, `FOREIGN KEY` e `UNIQUE`) da base de dados:

1. **Isolamento Total da App Flutter (Control Plane Only via FastAPI)**
   - A app `/app` (Flutter) **NUNCA** comunica diretamente com exchanges, **NUNCA** acede diretamente à base de dados e **NUNCA** guarda chaves API de exchanges ou de LLMs.
   - A app Flutter comunica **exclusivamente** com a **API FastAPI do `/backend`**, protegida por autenticação via `Authorization: Bearer <token>` ou cabeçalho `X-API-Key: <token>` (`API_AUTH_TOKEN`, modo fail-closed).
   - Todas as chaves de exchange, execução de ordens (`ccxt`), persistência (`SQLAlchemy` + `Alembic`) e decisão de risco residem exclusivamente no `/backend`.

2. **Arranque Obrigatório em Modo `PAPER` ou `TESTNET`**
   - Por omissão, o sistema arranca sempre em `TRADING_MODE=PAPER` (tanto em `backend/app/config.py` como no seed inicial de `bot_config`).
   - Na Fase 1 (e por política de segurança no arranque), `backend/app/config.py` aceita apenas `PAPER` ou `TESTNET`, **bloqueando explicitamente `LIVE`** no arranque da aplicação.

3. **Decisão AI em JSON Estrito + Validação Determinística no `risk_engine.py`**
   - Qualquer decisão emitida pelo agente AI tem de ser JSON estrito válido, sem `NaN`/`Infinity` e sem propriedades desconhecidas (`extra="forbid"` em `TradeSignal`).
   - Antes de qualquer simulação ou envio de ordem à exchange, o sinal tem de ser avaliado e aprovado pelo módulo determinístico [`risk_engine.py`](file:///Users/afonsodias/Documents/AIAgentCripto/AIAgentCripto/backend/app/risk_engine.py).
   - Se o `RiskEngine` rejeitar o sinal, a execução é bloqueada e os códigos/motivos de rejeição são registados.

4. **Apenas Spot (Sem Alavancagem nem Futuros)**
   - O sistema opera exclusivamente em mercado `SPOT` (`market_type = 'SPOT'`, `leverage = 1`).
   - Futuros, perpétuos, margem e alavancagem (`leverage != 1`) são proibidos por schema (`TradeSignal`, `Settings`, `RiskEngine`) e por constraints `CHECK (market_type = 'SPOT')` na base de dados.
   - Ordens `SELL` em Spot só são permitidas se existir posição Spot aberta suficiente para o par.

---

## 3. Fluxo de Dados End-to-End

```mermaid
flowchart LR
    EX["Exchange (ccxt - Spot)"] -->|Market Data / Balances| BE["Backend Python (FastAPI)"]
    BE -->|Contexto de Mercado| AI["Agente AI (Fases futuras)"]
    AI -->|JSON Estrito| PARSE["Schema Validator (TradeSignal)"]
    PARSE -->|TradeSignal + PortfolioState| RE["Risk Engine (risk_engine.py)"]
    RE -->|Aprovado| EXEC["Executor Spot (PAPER / TESTNET)"]
    RE -->|Rejeitado / Kill Switch| LOG["Registo de Rejeição"]
    EXEC --> EX
    EXEC -->|SQLAlchemy + Alembic| DB[("SQLite local / PostgreSQL futuro")]
    LOG -->|SQLAlchemy + Alembic| DB
    FL["App Flutter (/app - Painel de Controlo)"] <-->|"HTTPS + Bearer Token / X-API-Key"| BE
```

---

## 4. Especificação do `risk_engine.py`

O módulo [`risk_engine.py`](file:///Users/afonsodias/Documents/AIAgentCripto/AIAgentCripto/backend/app/risk_engine.py) implementa regras 100% determinísticas (utilizando `Decimal` para evitar erros de precisão binária):

1. **Kill Switch (`kill_switch`)**: Se ativo (`True`), bloqueia **todos** os sinais (`BUY`, `SELL`, `HOLD`) com `KILL_SWITCH_ACTIVE`.
2. **Spot-Only & Sem Alavancagem**: Rejeita qualquer sinal onde `market_type != "SPOT"` (`NON_SPOT_MARKET_FORBIDDEN`) ou `leverage != 1` (`LEVERAGE_FORBIDDEN`).
3. **Whitelist de Pares (`pair_whitelist`)**: Apenas pares explicitamente autorizados (ex.: `BTC/USDT`, `ETH/USDT`, normalizados para maiúsculas) são aceites; caso contrário rejeita com `PAIR_NOT_WHITELISTED`.
4. **Max Daily Drawdown (`max_daily_drawdown_pct`)**:
   - Calcula `daily_drawdown_pct = max(0, (daily_start_equity_quote - total_equity_quote) / daily_start_equity_quote)`.
   - Se `daily_drawdown_pct >= max_daily_drawdown_pct`, sinaliza `should_trigger_kill_switch = True` e bloqueia ordens (`BUY`/`SELL`) com `MAX_DAILY_DRAWDOWN_EXCEEDED`.
5. **Max Position Size (`max_position_size_pct` e `max_position_size_quote`)**:
   - Em `BUY`, valida que a exposição total projetada no par (`posição aberta atual + novo notional`) não excede `total_equity_quote * max_position_size_pct` nem `max_position_size_quote` (quando definido).
   - Valida também que existe saldo disponível em moeda quote (`available_quote_balance >= requested_notional`).
6. **Stop-Loss Obrigatório (`require_stop_loss = True`)**:
   - Em `BUY`, exige `entry_price > 0` e `stop_loss_price` válido (`0 < stop_loss_price < entry_price`).
   - Verifica se a distância percentual `(entry_price - stop_loss_price) / entry_price` está dentro do intervalo `[min_stop_loss_pct, max_stop_loss_pct]`.
   - Se `take_profit_price` estiver presente em `BUY`, valida que `take_profit_price > entry_price`.
7. **Validação Spot em `SELL`**:
   - Em `SELL`, exige posição Spot aberta no par (`open_positions_quote[symbol] > 0`) e garante que o notional a vender não ultrapassa a posição existente (sem short selling).

---

## 5. Persistência: SQLite com SQLAlchemy + Alembic (Migração Fácil para PostgreSQL)

Definido em [`backend/app/db/models.py`](file:///Users/afonsodias/Documents/AIAgentCripto/AIAgentCripto/backend/app/db/models.py) e [`backend/alembic/versions/0001_initial_schema.py`](file:///Users/afonsodias/Documents/AIAgentCripto/AIAgentCripto/backend/alembic/versions/0001_initial_schema.py):

- **`bot_config`**: Configuração singleton do bot (`singleton_guard = TRUE`), seed inicial em `PAPER` + `SPOT`, `pair_whitelist`, limites de risco e estado do `kill_switch`.
- **`signals`**: Registo dos sinais gerados pelo agente AI (`raw_ai_payload` em `JSON`, preços, confiança, `rationale`) e o resultado da avaliação determinística do `risk_engine.py` (`risk_status`, `risk_rejection_reasons`, `risk_evaluation`).
- **`orders`**: Ordens Spot associadas a `signals.id` (`ON DELETE RESTRICT`), com `client_order_id` único, estado de execução, preços, taxas e resposta da exchange.
- **`portfolio_snapshots`**: Retratos periódicos da carteira (`total_equity_quote`, `available_quote_balance`, `daily_start_equity_quote`, `daily_drawdown_pct`, `positions` em `JSON`).

### Portabilidade SQLite -> PostgreSQL
- Tipos portáveis em `SQLAlchemy 2.0`: UUIDs armazenados como `String(36)`, valores financeiros em `Numeric(20, 8)` / `Numeric(6, 4)` / `Numeric(8, 6)`, payloads estruturados em `JSON`, timestamps em `DateTime(timezone=True)` e todas as invariantes em `CheckConstraint`.
- `PRAGMA foreign_keys=ON` ativado automaticamente por ligação em SQLite ([`session.py`](file:///Users/afonsodias/Documents/AIAgentCripto/AIAgentCripto/backend/app/db/session.py)).
- `render_as_batch=True` ativado no Alembic para migrações `ALTER TABLE` seguras em SQLite.
- Para migrar para PostgreSQL no futuro, basta alterar `DATABASE_URL` (ex.: `postgresql+psycopg://...`) e executar `alembic upgrade head`.

---

## 6. Roadmap por Fases

- **Fase 1 (Atual)**: Estrutura do repositório, `ARCHITECTURE.md`, schema SQLAlchemy + migração inicial Alembic em SQLite dentro de `/backend`, API FastAPI protegida por `X-API-Key` / `Bearer Token`, `risk_engine.py` determinístico e testes unitários em `pytest`. *(Sem app Flutter e sem prompts de LLM nesta fase.)*
- **Fase 2 (Futura)**: Integração `ccxt` Spot em modo `PAPER`/`TESTNET`, persistência completa de sinais/ordens/snapshots e endpoints operacionais protegidos para o painel.
- **Fase 3 (Futura)**: Agente AI com saída JSON estrita integrada no pipeline do `risk_engine.py`.
- **Fase 4 (Futura)**: Painel de controlo Flutter em `/app` comunicando exclusivamente com a API FastAPI do `/backend`.
