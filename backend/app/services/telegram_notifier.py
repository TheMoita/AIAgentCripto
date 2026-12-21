"""Lightweight, fail-safe Telegram notification service using httpx."""

import html
import logging
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

import httpx

if TYPE_CHECKING:
    from app.config import Settings
    from app.execution.base import ExecutionResult

logger = logging.getLogger(__name__)


def _fmt_num(value: Any, decimals: int = 2, signed: bool = False) -> str:
    """Format Decimal/numeric values cleanly for HTML alerts without crashing on None."""
    if value is None:
        return "N/A"
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception:
        return html.escape(str(value))

    quant = Decimal("1") if decimals <= 0 else Decimal("1." + "0" * decimals)
    try:
        rounded = dec.quantize(quant)
    except Exception:
        rounded = dec
    if signed and rounded > Decimal("0"):
        return f"+{rounded}"
    return str(rounded)


def _fmt_price(value: Any) -> str:
    """Format asset price preserving meaningful decimals without trailing zero clutter."""
    if value is None:
        return "N/A"
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception:
        return html.escape(str(value))
    normalized = format(dec.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".") or "0"
    return normalized


class TelegramNotifier:
    """Fail-safe Telegram Bot API client sending concise HTML messages via httpx."""

    _BASE_URL = "https://api.telegram.org"

    def __init__(
        self,
        *,
        enabled: bool = False,
        bot_token: str = "",
        chat_id: str = "",
        timeout_seconds: float = 5.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._enabled = bool(enabled)
        self._bot_token = (bot_token or "").strip()
        self._chat_id = (chat_id or "").strip()
        self._timeout_seconds = timeout_seconds
        self._http_client = http_client

    @classmethod
    def from_settings(
        cls,
        settings: "Settings",
        http_client: Optional[httpx.Client] = None,
    ) -> "TelegramNotifier":
        """Build a TelegramNotifier instance from validated Settings."""
        return cls(
            enabled=settings.telegram_enabled,
            bot_token=settings.telegram_bot_token,
            chat_id=settings.telegram_chat_id,
            http_client=http_client,
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def is_configured(self) -> bool:
        return self._enabled and bool(self._bot_token) and bool(self._chat_id)

    def _mask_token(self, text: str) -> str:
        if self._bot_token and self._bot_token in text:
            return text.replace(self._bot_token, "[REDACTED]")
        return text

    def send(self, text: str) -> bool:
        """Send an HTML message via Telegram HTTP API; returns False silently on any error."""
        if not self.is_configured:
            return False

        url = f"{self._BASE_URL}/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        try:
            if self._http_client is not None:
                response = self._http_client.post(
                    url, json=payload, timeout=self._timeout_seconds
                )
            else:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(url, json=payload)

            if response.status_code != 200:
                snippet = self._mask_token((response.text or "")[:200])
                logger.warning(
                    "Telegram sendMessage failed with HTTP %s: %s",
                    response.status_code,
                    snippet,
                )
                return False

            try:
                body = response.json()
                if isinstance(body, dict) and body.get("ok") is False:
                    logger.warning(
                        "Telegram API rejected message: %s",
                        self._mask_token(str(body.get("description", "unknown error"))),
                    )
                    return False
            except ValueError:
                pass
            return True
        except Exception as exc:
            logger.warning(
                "Telegram notification failed (%s): %s",
                type(exc).__name__,
                self._mask_token(str(exc)),
            )
            return False

    def notify_startup(self, trading_mode: str, execution_mode: str) -> bool:
        """Notify that the CAIA backend started (e.g. after Raspberry Pi reboot)."""
        text = (
            "🤖 <b>CAIA Online</b>\n"
            f"• Modo: <code>{html.escape(str(trading_mode))}</code> | "
            f"<code>{html.escape(str(execution_mode))}</code>"
        )
        return self.send(text)

    def notify_open(
        self,
        symbol: str,
        entry_price: Any,
        usdt_amount: Any,
        stop_loss: Any,
        take_profit: Any,
        trading_mode: str,
        reason: str = "",
    ) -> bool:
        """Notify when a Spot BUY position is opened."""
        lines = [
            f"🟢 <b>BUY {html.escape(str(symbol))}</b> [<code>{html.escape(str(trading_mode))}</code>]",
            f"• Entrada: <code>{_fmt_price(entry_price)}</code> | Valor: <code>{_fmt_num(usdt_amount)} USDT</code>",
            f"• SL: <code>{_fmt_price(stop_loss)}</code> | TP: <code>{_fmt_price(take_profit)}</code>",
        ]
        cleaned_reason = (reason or "").strip()
        if cleaned_reason:
            truncated = cleaned_reason[:280]
            lines.append(f"• Motivo: {html.escape(truncated)}")
        return self.send("\n".join(lines))

    def notify_close(
        self,
        symbol: str,
        trigger: str,
        exit_price: Any,
        pnl_usdt: Any,
        pnl_pct: Any,
        trading_mode: str,
        hybrid_note: str = "",
    ) -> bool:
        """Notify when a Spot position is closed (SL, TP, SIGNAL, or MANUAL)."""
        is_loss = False
        try:
            if pnl_usdt is not None and Decimal(str(pnl_usdt)) < Decimal("0"):
                is_loss = True
        except Exception:
            pass
        icon = "🔴" if is_loss else "✅"
        pct_str = f"{_fmt_num(pnl_pct, signed=True)}%" if pnl_pct is not None else "N/A"
        lines = [
            f"{icon} <b>FECHO {html.escape(str(symbol))}</b> "
            f"({html.escape(str(trigger))}) [<code>{html.escape(str(trading_mode))}</code>]",
            f"• Saída: <code>{_fmt_price(exit_price)}</code>",
            f"• PnL: <code>{_fmt_num(pnl_usdt, signed=True)} USDT</code> (<code>{pct_str}</code>)",
        ]
        cleaned_note = (hybrid_note or "").strip()
        if cleaned_note:
            lines.append(f"• {html.escape(cleaned_note[:160])}")
        return self.send("\n".join(lines))

    def notify_error(self, context: str, detail: str) -> bool:
        """Notify on a critical system or LLM cycle error."""
        truncated_detail = (str(detail) or "").strip()[:500]
        text = (
            f"⚠️ <b>Erro CAIA: {html.escape(str(context))}</b>\n"
            f"<pre>{html.escape(truncated_detail)}</pre>"
        )
        return self.send(text)

    def notify_pause_changed(self, paused: bool, trading_mode: str) -> bool:
        """Notify discretely when new entries are paused or resumed."""
        safe_mode = html.escape(str(trading_mode))
        if paused:
            text = (
                f"⏸️ <b>CAIA: Novas Entradas Pausadas</b> [<code>{safe_mode}</code>]\n"
                "• Monitor de SL/TP e gestão de posições abertas continuam ativos."
            )
        else:
            text = (
                f"▶️ <b>CAIA: Novas Entradas Retomadas</b> [<code>{safe_mode}</code>]\n"
                "• O agente volta a avaliar oportunidades de compra."
            )
        return self.send(text)


def notify_execution_result(
    notifier: Optional[TelegramNotifier],
    execution: Optional["ExecutionResult"],
    trading_mode: str,
    reason: str = "",
    hybrid_note: str = "",
) -> bool:
    """Dispatch open/close Telegram alert for a committed ExecutionResult."""
    if notifier is None or execution is None or not notifier.is_configured:
        return False
    if execution.side == "BUY":
        combined_reason = (reason or "").strip()
        if hybrid_note.strip():
            combined_reason = (
                f"{hybrid_note.strip()} — {combined_reason}"
                if combined_reason
                else hybrid_note.strip()
            )
        return notifier.notify_open(
            symbol=execution.symbol,
            entry_price=execution.fill_price,
            usdt_amount=execution.notional_quote,
            stop_loss=execution.stop_loss_price,
            take_profit=execution.take_profit_price,
            trading_mode=trading_mode,
            reason=combined_reason,
        )
    return notifier.notify_close(
        symbol=execution.symbol,
        trigger=execution.trigger_source,
        exit_price=execution.fill_price,
        pnl_usdt=execution.realized_pnl_quote,
        pnl_pct=execution.realized_pnl_pct,
        trading_mode=trading_mode,
        hybrid_note=hybrid_note,
    )
