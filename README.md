# AIAgentCripto (CAIA)

Sistema pessoal de trading **Spot-only** em criptomoedas assistido por agente IA, com validação determinística de risco (`risk_engine.py`), persistência em SQLite (`SQLAlchemy` + `Alembic`) e app de supervisão Flutter em `/app`.

Consultar [ARCHITECTURE.md](ARCHITECTURE.md) e [SPEC.md](SPEC.md) para regras de segurança, máquina de estados dos sinais e limites de risco.

---

## Docker / Deploy 24/7

O serviço `caia-backend` corre em contentor `python:3.12-slim` como utilizador não-root (`appuser`, UID/GID `1000`), aplica `alembic upgrade head` no arranque e executa `uvicorn` com **1 único worker** (`--workers 1`) para garantir consistência do SQLite WAL, do `TradingScheduler` e do lock em memória `cycle_running`.

### 1. Preparar configuração

1. Copiar `backend/.env.example` para `backend/.env`:
   ```bash
   cp backend/.env.example backend/.env
   ```
2. Para operação contínua 24/7 em VPS/Docker, configurar no `backend/.env`:
   - `TRADING_MODE=PAPER` (ou `TESTNET`; `LIVE` é bloqueado no arranque)
   - `SCHEDULER_ENABLED=true`
   - `API_AUTH_TOKEN=<token-aleatorio-forte>`
   - `LLM_PROVIDER=gemini` (e respetivo `LLM_API_KEY` / `LLM_MODEL` / `LLM_FALLBACK_MODELS`)
3. Num VPS Linux, garantir que a pasta persistente pertence ao UID/GID `1000` (`appuser` no contentor):
   ```bash
   mkdir -p backend/data
   chown -R 1000:1000 backend/data
   ```
4. *(Opcional)* Para limitar o bind da porta `8000` (ex.: atrás de Nginx/Caddy ou Tailscale), definir `BIND_HOST` ao invocar o Compose:
   ```bash
   BIND_HOST=127.0.0.1 docker compose up -d --build
   ```

### 2. Build e arranque

```bash
docker compose up -d --build
```

### 3. Estado, healthcheck e logs

```bash
docker compose ps
docker compose logs -f caia-backend
```

Verificar o endpoint de saúde diretamente:

```bash
curl -fsS http://127.0.0.1:8000/health
```

### 4. Atualização e reinício

```bash
git pull
docker compose up -d --build
```

As migrações Alembic são aplicadas automaticamente antes do arranque do servidor.

### 5. Backup seguro do SQLite (WAL)

Como a base de dados opera em modo `WAL` (`PRAGMA journal_mode=WAL`), **não copiar apenas o ficheiro `.db` diretamente com `cp` enquanto o contentor escreve** — usar a API de backup online do `sqlite3` dentro do contentor para incluir frames do `-wal` de forma atómica:

```bash
mkdir -p backups
docker compose exec -T caia-backend python -c "
import sqlite3
src = sqlite3.connect('/app/data/ai_agent_cripto.db')
dst = sqlite3.connect('/app/data/backup.db')
src.backup(dst)
dst.close()
src.close()
"
mv backend/data/backup.db "backups/caia-$(date -u +%Y%m%d-%H%M%S).db"
```

### 6. Parar o contentor

```bash
docker compose down
```
