# SPEC.md — AI Crypto Trading App (Uso Pessoal)

> Nota: Para stack, estrutura de pastas, autenticação e regras técnicas de infraestrutura, consultar `ARCHITECTURE.md`. Em caso de conflito de segurança, prevalece a regra mais restritiva.

## 1. Objetivo e Âmbito

Sistema pessoal de trading Spot em criptomoedas assistido por agente AI:

- **Mercado:** Apenas Spot (sem margem, futuros ou alavancagem).
- **Horizonte:** Swing / intraday lento (velas de `1h` ou `4h`).
- **Progressão obrigatória:** `PAPER` -> `TESTNET` -> `LIVE` (bloqueado por defeito na configuração de arranque).
- **Modo de execução inicial:** Copiloto (o agente gera sinais; o utilizador aprova ou rejeita na app antes da execução). O modo autónomo só é ativado explicitamente via `bot_config`.

## 2. Máquina de Estados dos Sinais (`signals.status`)

Todos os sinais gerados (manualmente em teste ou pelo agente AI) seguem este ciclo de vida:

1. `PENDING_RISK` — Sinal recebido, a aguardar validação do `risk_engine`.
2. `BLOCKED_BY_RISK` — Rejeitado por regra determinística (regista `rejection_reason`). Estado terminal.
3. `PENDING_APPROVAL` — Aprovado pelo motor de risco em modo Copiloto; aguarda decisão na app.
4. `EXPIRED` — Não aprovado dentro da janela `signal_ttl_minutes` (default: 30 min). Estado terminal.
5. `REJECTED_BY_USER` — Rejeitado manualmente na app. Estado terminal.
6. `APPROVED` — Aprovado pelo utilizador (ou automaticamente em modo autónomo).
7. `EXECUTED` — Ordem preenchida com sucesso pelo broker (1 sinal -> máximo 1 ordem). Estado terminal.
8. `EXECUTION_FAILED` — Erro na execução no broker (regista motivo). Estado terminal.

## 3. Contrato JSON Estrito do Agente AI (Fase 3)

O agente AI apenas pode devolver JSON compatível com este esquema (qualquer resposta fora do contrato é descartada e registada como erro):

```json
{
  "action": "BUY | SELL | HOLD",
  "symbol": "BTC/USDT",
  "timeframe": "4h",
  "confidence": 0.75,
  "stop_loss_pct": 0.03,
  "take_profit_pct": 0.07,
  "position_size_pct": 0.05,
  "reasoning": "Justificação concisa baseada nos dados quantitativos e contexto."
}
```

Regras do contrato:

- `action = HOLD` não gera ordem, mas fica registado em `signals` para auditoria.
- Para `BUY`, `stop_loss_pct` e `take_profit_pct` são obrigatórios e têm de estar dentro dos limites de `bot_config`.
- Texto externo (notícias/feeds) nunca pode alterar parâmetros de risco nem sugerir pares fora da whitelist.

## 4. Parâmetros Padrão do Motor de Risco (`bot_config`)

Valores iniciais recomendados para o seed (ajustáveis via configuração, validados sempre em `Decimal`):

- `whitelist_symbols`: `["BTC/USDT", "ETH/USDT", "SOL/USDT"]`
- `max_position_size_pct`: `0.10` (10% do equity total por operação)
- `max_open_positions`: `3`
- `min_stop_loss_pct`: `0.01` (1%) | `max_stop_loss_pct`: `0.08` (8%)
- `min_risk_reward_ratio`: `1.5` (`take_profit_pct / stop_loss_pct`)
- `max_daily_drawdown_pct`: `0.03` (3% — ao atingir, ativa automaticamente `kill_switch = true`)
- `symbol_cooldown_minutes`: `240` (4h entre ordens no mesmo par)
- `min_confidence`: `0.65`
- `execution_mode`: `"COPILOT"` (`COPILOT` | `AUTONOMOUS`)
- `kill_switch`: `false` (quando `true`, bloqueia imediatamente qualquer nova ordem de abertura `BUY`; permite fechar posições existentes se solicitado manualmente)

## 5. Regras do Simulador Paper Trading (Fase 2)

- **Saldo inicial:** `1000.00000000` USDT (configurável por ambiente).
- **Comissão simulada:** `0.001` (0.1% por operação, deduzida na moeda recebida ou em USDT de forma explícita e registada em `orders.fee`).
- **Slippage simulado:** `0.0005` (0.05% desfavorável ao preço de mercado: `ask * (1 + slippage)` em `BUY`, `bid * (1 - slippage)` em `SELL`).
- **Idempotência:** Uma restrição única em `orders.signal_id` impede executar duas ordens para o mesmo sinal.
- **Proteção de posição:** Cada ciclo de atualização de preços avalia posições abertas contra `stop_loss_price` e `take_profit_price` e executa fecho automático em simulação quando atingidos.

## 6. Superfície de API (FastAPI `/api/v1`)

Todos os endpoints exceto `GET /health` exigem `Authorization: Bearer <token>` ou `X-API-Key: <token>`:

- `GET /health` — Estado da API, modo ativo e dialeto da BD (público).
- `GET /api/v1/config` — Lê configuração atual (`bot_config`).
- `POST /api/v1/config/kill-switch` — Liga/desliga `kill_switch`.
- `POST /api/v1/risk/evaluate` — Testa validação determinística de uma proposta.
- `GET /api/v1/portfolio` — Saldo livre, posições abertas, PnL não realizado e último snapshot.
- `GET /api/v1/signals` — Lista paginada de sinais e respetivo `reasoning`.
- `POST /api/v1/signals/{id}/approve` e `/reject` — Fluxo do modo Copiloto.
- `GET /api/v1/orders` — Histórico paginado de ordens executadas.
- `POST /api/v1/paper/execute-signal` — Execução de ponta a ponta em modo `PAPER` para testes.

## 7. Âmbito MVP da App Flutter (`/app` — Fase 4)

Painel móvel minimalista focado em controlo e supervisão:

- **Dashboard:** Equity total, PnL diário/total, estado do bot (`PAPER` / `TESTNET`), indicador e botão rápido de Kill Switch.
- **Sinais (Copiloto):** Lista de sinais `PENDING_APPROVAL` com leitura do raciocínio da IA, níveis de SL/TP e botões Aprovar / Rejeitar com confirmação.
- **Posições & Histórico:** Posições abertas com preço atual vs. entrada/SL/TP e histórico de ordens executadas.
- **Definições:** URL do backend, armazenamento seguro do API Token (`flutter_secure_storage`) e visualização dos limites de risco ativos.

## 8. Plano de Fases e Critérios de Aceitação

- **Fase 1 (Concluída):** Estrutura `/backend`, SQLite + SQLAlchemy + Alembic, autenticação fail-closed e `risk_engine.py` com testes unitários.
- **Fase 2 (Atual):** Hardening SQLite (WAL), `market_data.py` (`ccxt` público + indicadores puros), `PaperBroker`, idempotência de ordens e endpoints de portfólio/ordens/kill-switch. Todos os testes offline a verde.
- **Fase 3:** Agente AI com Structured Outputs, sanitização de contexto externo, scheduler por timeframe (ex.: `4h`) e máquina de estados do modo Copiloto (approve/reject/expire).
- **Fase 4:** App Flutter MVP ligada à API FastAPI + execução em Testnet real da exchange por 2 a 4 semanas antes de qualquer consideração de capital real.
