"""Application configuration enforcing mandatory PAPER/TESTNET startup and Spot-only mode."""

import os
from decimal import Decimal
from pathlib import Path
from typing import Dict, FrozenSet, Literal, Mapping, Optional, Tuple, Union

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import RiskConfig, _normalize_symbol

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ENV_FILE = BACKEND_DIR / ".env"
_ALLOWED_THINKING_LEVELS = ("minimal", "low", "medium", "high", "xhigh")


def _parse_bool(raw: Optional[str], default: bool) -> bool:
    if raw is None or raw.strip() == "":
        return default
    lowered = raw.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"Invalid boolean value '{raw}'.")


def _parse_whitelist(raw: Optional[str]) -> FrozenSet[str]:
    if raw is None or raw.strip() == "":
        return frozenset({"BTC/USDT", "ETH/USDT", "SOL/USDT"})
    items = [item.strip().upper() for item in raw.split(",") if item.strip()]
    if not items:
        raise ValueError("PAIR_WHITELIST must contain at least one trading pair.")
    return frozenset(items)


def _parse_model_list(raw: Optional[str]) -> Tuple[str, ...]:
    if raw is None or raw.strip() == "":
        return ()
    return tuple(item.strip() for item in raw.split(",") if item.strip())


def _parse_optional_int(raw: Optional[str]) -> Optional[int]:
    if raw is None or raw.strip() == "":
        return None
    return int(raw.strip())


def _parse_optional_thinking_level(raw: Optional[str]) -> Optional[str]:
    if raw is None or raw.strip() == "":
        return None
    normalized = raw.strip().lower()
    if normalized not in _ALLOWED_THINKING_LEVELS:
        raise ValueError(
            f"Invalid LLM_THINKING_LEVEL '{raw}'. Allowed: {', '.join(_ALLOWED_THINKING_LEVELS)}."
        )
    return normalized


def _parse_pair_blacklist(raw: Optional[str]) -> FrozenSet[str]:
    if raw is None or raw.strip() == "":
        return frozenset({"NVDAB/USDT"})
    items = []
    for item in raw.split(","):
        cleaned = item.strip().upper()
        if not cleaned:
            continue
        items.append(_normalize_symbol(cleaned) if "/" in cleaned else cleaned)
    return frozenset(items)


class Settings(BaseModel):
    """Runtime settings with strict startup guards for trading mode and market type."""

    model_config = ConfigDict(extra="forbid")

    trading_mode: Literal["PAPER", "TESTNET"] = "PAPER"
    market_type: Literal["SPOT"] = "SPOT"
    exchange_id: str = Field(default="binance", min_length=1)

    pair_whitelist: FrozenSet[str] = Field(
        default_factory=lambda: frozenset({"BTC/USDT", "ETH/USDT", "SOL/USDT"})
    )
    max_position_size_pct: Decimal = Field(default=Decimal("0.10"))
    max_position_size_quote: Optional[Decimal] = Field(default=None)
    max_open_positions: int = Field(default=3, ge=1)
    min_stop_loss_pct: Decimal = Field(default=Decimal("0.01"))
    max_stop_loss_pct: Decimal = Field(default=Decimal("0.08"))
    min_risk_reward_ratio: Decimal = Field(default=Decimal("1.5"))
    max_daily_drawdown_pct: Decimal = Field(default=Decimal("0.03"))
    symbol_cooldown_minutes: int = Field(default=240, ge=0)
    min_confidence: Decimal = Field(default=Decimal("0.65"))
    execution_mode: Literal["COPILOT", "AUTONOMOUS"] = "COPILOT"
    signal_ttl_minutes: int = Field(default=30, ge=1)
    sl_cooldown_hours: int = Field(default=8, ge=0)
    universe_mode: Literal["WHITELIST", "DYNAMIC_SCANNER"] = "WHITELIST"
    scanner_max_candidates: int = Field(default=4, ge=1, le=20)
    scanner_min_volume_usdt: Decimal = Field(
        default=Decimal("50000000"), gt=Decimal("0")
    )
    scanner_pair_blacklist: FrozenSet[str] = Field(
        default_factory=lambda: frozenset({"NVDAB/USDT"})
    )
    kill_switch: bool = False

    paper_initial_balance_usdt: Decimal = Field(
        default=Decimal("1000.00000000"), gt=Decimal("0")
    )
    paper_fee_rate: Decimal = Field(default=Decimal("0.001"), ge=Decimal("0"))
    paper_slippage_rate: Decimal = Field(default=Decimal("0.0005"), ge=Decimal("0"))
    max_approval_price_drift_pct: Decimal = Field(
        default=Decimal("0.02"), gt=Decimal("0"), lt=Decimal("1")
    )

    llm_provider: Literal["mock", "gemini", "openai_compatible"] = "mock"
    llm_model: str = Field(default="mock-deterministic-v1", min_length=1)
    llm_fallback_models: Tuple[str, ...] = ()
    llm_api_key: Optional[str] = Field(default=None)
    llm_base_url: Optional[str] = Field(default=None)
    llm_timeout_seconds: float = Field(default=18.0, gt=0.0, le=300.0)
    llm_model_budget_seconds: float = Field(default=40.0, gt=0.0, le=300.0)
    llm_max_retries: int = Field(default=3, ge=0, le=5)
    llm_retry_jitter_max_seconds: float = Field(default=1.5, ge=0.0, le=5.0)
    llm_retry_max_delay_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    llm_max_output_tokens: int = Field(default=2048, ge=64, le=65536)
    llm_thinking_budget: Optional[int] = Field(default=None, ge=0)
    llm_thinking_level: Optional[str] = Field(default=None)
    llm_symbol_delay_seconds: float = Field(default=3.0, ge=0.0, le=60.0)
    max_daily_llm_calls: int = Field(default=30, ge=1)
    analysis_timeframe: str = Field(default="4h", min_length=1)

    scheduler_enabled: bool = False
    monitor_interval_seconds: int = Field(default=120, ge=5)
    analysis_interval_seconds: int = Field(default=14400, ge=60)
    analysis_start_offset_seconds: int = Field(default=90, ge=0, le=900)

    database_url: str = Field(
        default="sqlite:///./data/ai_agent_cripto.db", min_length=1
    )
    api_auth_token: Optional[str] = Field(default=None)

    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    hybrid_trigger_enabled: bool = True
    hybrid_price_change_pct: float = Field(default=3.0, gt=0.0, le=100.0)
    hybrid_window_minutes: int = Field(default=60, ge=1, le=1440)
    hybrid_cooldown_minutes: int = Field(default=120, ge=1, le=1440)
    hybrid_skip_near_cycle_minutes: int = Field(default=15, ge=0, le=120)
    hybrid_max_triggers_per_day: int = Field(default=8, ge=0, le=100)

    @field_validator("trading_mode", mode="before")
    @classmethod
    def enforce_paper_or_testnet(cls, value: str) -> str:
        normalized = str(value).strip().upper()
        if normalized == "LIVE":
            raise ValueError(
                "Startup blocked: TRADING_MODE=LIVE is forbidden. System must start in PAPER or TESTNET."
            )
        if normalized not in ("PAPER", "TESTNET"):
            raise ValueError(
                f"Invalid TRADING_MODE '{value}'. Allowed startup modes: PAPER, TESTNET."
            )
        return normalized

    @field_validator("market_type", mode="before")
    @classmethod
    def enforce_spot_only(cls, value: str) -> str:
        normalized = str(value).strip().upper()
        if normalized != "SPOT":
            raise ValueError(
                f"Startup blocked: MARKET_TYPE={normalized} is forbidden. Only SPOT is allowed."
            )
        return normalized

    @field_validator("execution_mode", mode="before")
    @classmethod
    def normalize_execution_mode(cls, value: str) -> str:
        normalized = str(value).strip().upper()
        if normalized not in ("COPILOT", "AUTONOMOUS"):
            raise ValueError(
                f"Invalid EXECUTION_MODE '{value}'. Allowed modes: COPILOT, AUTONOMOUS."
            )
        return normalized

    @field_validator("llm_thinking_level", mode="before")
    @classmethod
    def normalize_thinking_level(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return _parse_optional_thinking_level(str(value))

    @field_validator("universe_mode", mode="before")
    @classmethod
    def normalize_universe_mode(cls, value: str) -> str:
        normalized = str(value).strip().upper()
        if normalized not in ("WHITELIST", "DYNAMIC_SCANNER"):
            raise ValueError(
                f"Invalid UNIVERSE_MODE '{value}'. Allowed modes: WHITELIST, DYNAMIC_SCANNER."
            )
        return normalized

    @field_validator("llm_provider", mode="before")
    @classmethod
    def normalize_llm_provider(cls, value: str) -> str:
        normalized = str(value).strip().lower()
        if normalized not in ("mock", "gemini", "openai_compatible"):
            raise ValueError(
                f"Invalid LLM_PROVIDER '{value}'. Allowed: mock, gemini, openai_compatible."
            )
        return normalized

    @field_validator("api_auth_token", "llm_api_key", "llm_base_url", mode="before")
    @classmethod
    def normalize_optional_secrets(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        stripped = str(value).strip()
        return stripped if stripped else None

    @field_validator("telegram_bot_token", "telegram_chat_id", mode="before")
    @classmethod
    def normalize_telegram_strings(cls, value: Optional[str]) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("DATABASE_URL must not be empty.")
        return stripped

    def to_risk_config(self) -> RiskConfig:
        """Build a RiskConfig instance from validated application settings."""
        return RiskConfig(
            pair_whitelist=self.pair_whitelist,
            max_position_size_pct=self.max_position_size_pct,
            max_position_size_quote=self.max_position_size_quote,
            max_open_positions=self.max_open_positions,
            require_stop_loss=True,
            min_stop_loss_pct=self.min_stop_loss_pct,
            max_stop_loss_pct=self.max_stop_loss_pct,
            min_risk_reward_ratio=self.min_risk_reward_ratio,
            max_daily_drawdown_pct=self.max_daily_drawdown_pct,
            symbol_cooldown_minutes=self.symbol_cooldown_minutes,
            min_confidence=self.min_confidence,
            execution_mode=self.execution_mode,
            signal_ttl_minutes=self.signal_ttl_minutes,
            sl_cooldown_hours=self.sl_cooldown_hours,
            universe_mode=self.universe_mode,
            scanner_max_candidates=self.scanner_max_candidates,
            scanner_min_volume_usdt=self.scanner_min_volume_usdt,
            kill_switch=self.kill_switch,
        )


def load_settings(
    env: Optional[Mapping[str, str]] = None,
    env_file: Optional[Union[str, Path]] = None,
) -> Settings:
    """Load and validate Settings from provided mapping or backend/.env + OS environment."""
    if env is None:
        target_env_file = Path(env_file) if env_file is not None else DEFAULT_ENV_FILE
        merged: Dict[str, str] = {}
        if target_env_file.is_file():
            for key, value in dotenv_values(target_env_file).items():
                if value is not None:
                    merged[key] = value
        merged.update(os.environ)
        source: Mapping[str, str] = merged
    else:
        source = env

    raw_max_quote = source.get("MAX_POSITION_SIZE_QUOTE", "").strip()
    max_quote = Decimal(raw_max_quote) if raw_max_quote else None

    return Settings(
        trading_mode=source.get("TRADING_MODE", "PAPER"),
        market_type=source.get("MARKET_TYPE", "SPOT"),
        exchange_id=source.get("EXCHANGE_ID", "binance").strip().lower(),
        pair_whitelist=_parse_whitelist(source.get("PAIR_WHITELIST")),
        max_position_size_pct=Decimal(source.get("MAX_POSITION_SIZE_PCT", "0.10")),
        max_position_size_quote=max_quote,
        max_open_positions=int(source.get("MAX_OPEN_POSITIONS", "3")),
        min_stop_loss_pct=Decimal(source.get("MIN_STOP_LOSS_PCT", "0.01")),
        max_stop_loss_pct=Decimal(source.get("MAX_STOP_LOSS_PCT", "0.08")),
        min_risk_reward_ratio=Decimal(source.get("MIN_RISK_REWARD_RATIO", "1.5")),
        max_daily_drawdown_pct=Decimal(source.get("MAX_DAILY_DRAWDOWN_PCT", "0.03")),
        symbol_cooldown_minutes=int(source.get("SYMBOL_COOLDOWN_MINUTES", "240")),
        min_confidence=Decimal(source.get("MIN_CONFIDENCE", "0.65")),
        execution_mode=source.get("EXECUTION_MODE", "COPILOT"),
        signal_ttl_minutes=int(source.get("SIGNAL_TTL_MINUTES", "30")),
        sl_cooldown_hours=int(source.get("SL_COOLDOWN_HOURS", "8")),
        universe_mode=source.get("UNIVERSE_MODE", "WHITELIST"),
        scanner_max_candidates=int(source.get("SCANNER_MAX_CANDIDATES", "4")),
        scanner_min_volume_usdt=Decimal(
            source.get("SCANNER_MIN_VOLUME_USDT", "50000000")
        ),
        scanner_pair_blacklist=_parse_pair_blacklist(
            source.get("SCANNER_PAIR_BLACKLIST")
        ),
        kill_switch=_parse_bool(source.get("KILL_SWITCH"), default=False),
        paper_initial_balance_usdt=Decimal(
            source.get("PAPER_INITIAL_BALANCE_USDT", "1000.00000000")
        ),
        paper_fee_rate=Decimal(source.get("PAPER_FEE_RATE", "0.001")),
        paper_slippage_rate=Decimal(source.get("PAPER_SLIPPAGE_RATE", "0.0005")),
        max_approval_price_drift_pct=Decimal(
            source.get("MAX_APPROVAL_PRICE_DRIFT_PCT", "0.02")
        ),
        llm_provider=source.get("LLM_PROVIDER", "mock"),
        llm_model=source.get("LLM_MODEL", "mock-deterministic-v1").strip(),
        llm_fallback_models=_parse_model_list(source.get("LLM_FALLBACK_MODELS")),
        llm_api_key=source.get("LLM_API_KEY"),
        llm_base_url=source.get("LLM_BASE_URL"),
        llm_timeout_seconds=float(source.get("LLM_TIMEOUT_SECONDS", "18")),
        llm_model_budget_seconds=float(
            source.get("LLM_MODEL_BUDGET_SECONDS", "40")
        ),
        llm_max_retries=int(source.get("LLM_MAX_RETRIES", "3")),
        llm_retry_jitter_max_seconds=float(
            source.get("LLM_RETRY_JITTER_MAX_SECONDS", "1.5")
        ),
        llm_retry_max_delay_seconds=float(
            source.get("LLM_RETRY_MAX_DELAY_SECONDS", "30")
        ),
        llm_max_output_tokens=int(source.get("LLM_MAX_OUTPUT_TOKENS", "2048")),
        llm_thinking_budget=_parse_optional_int(source.get("LLM_THINKING_BUDGET")),
        llm_thinking_level=_parse_optional_thinking_level(
            source.get("LLM_THINKING_LEVEL")
        ),
        llm_symbol_delay_seconds=float(source.get("LLM_SYMBOL_DELAY_SECONDS", "3")),
        max_daily_llm_calls=int(source.get("MAX_DAILY_LLM_CALLS", "30")),
        analysis_timeframe=source.get("ANALYSIS_TIMEFRAME", "4h").strip(),
        scheduler_enabled=_parse_bool(source.get("SCHEDULER_ENABLED"), default=False),
        monitor_interval_seconds=int(source.get("MONITOR_INTERVAL_SECONDS", "120")),
        analysis_interval_seconds=int(
            source.get("ANALYSIS_INTERVAL_SECONDS", "14400")
        ),
        analysis_start_offset_seconds=int(
            source.get("ANALYSIS_START_OFFSET_SECONDS", "90")
        ),
        database_url=source.get(
            "DATABASE_URL", "sqlite:///./data/ai_agent_cripto.db"
        ),
        api_auth_token=source.get("API_AUTH_TOKEN"),
        telegram_enabled=_parse_bool(source.get("TELEGRAM_ENABLED"), default=False),
        telegram_bot_token=source.get("TELEGRAM_BOT_TOKEN") or "",
        telegram_chat_id=source.get("TELEGRAM_CHAT_ID") or "",
        hybrid_trigger_enabled=_parse_bool(
            source.get("HYBRID_TRIGGER_ENABLED"), default=True
        ),
        hybrid_price_change_pct=float(
            source.get("HYBRID_PRICE_CHANGE_PCT", "3.0")
        ),
        hybrid_window_minutes=int(source.get("HYBRID_WINDOW_MINUTES", "60")),
        hybrid_cooldown_minutes=int(source.get("HYBRID_COOLDOWN_MINUTES", "120")),
        hybrid_skip_near_cycle_minutes=int(
            source.get("HYBRID_SKIP_NEAR_CYCLE_MINUTES", "15")
        ),
        hybrid_max_triggers_per_day=int(
            source.get("HYBRID_MAX_TRIGGERS_PER_DAY", "8")
        ),
    )
