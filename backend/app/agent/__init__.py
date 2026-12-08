"""AI trading agent package: context sanitization, structured schemas, providers, and runner."""

from app.agent.context import (
    ExternalContextProvider,
    NullExternalContextProvider,
    SafeContextCollector,
    build_untrusted_news_block,
    sanitize_news_text,
)
from app.agent.providers import (
    GeminiLLMProvider,
    LLMProvider,
    LLMProviderError,
    LLMResponse,
    MockLLMProvider,
    OpenAICompatibleLLMProvider,
    SYSTEM_PROMPT,
    build_llm_provider,
)
from app.agent.runner import AgentRunOutcome, TradingAgentRunner
from app.agent.schemas import AgentSignalOutput, parse_agent_output_json

__all__ = [
    "AgentRunOutcome",
    "AgentSignalOutput",
    "ExternalContextProvider",
    "GeminiLLMProvider",
    "LLMProvider",
    "LLMProviderError",
    "LLMResponse",
    "MockLLMProvider",
    "NullExternalContextProvider",
    "OpenAICompatibleLLMProvider",
    "SYSTEM_PROMPT",
    "SafeContextCollector",
    "TradingAgentRunner",
    "build_llm_provider",
    "build_untrusted_news_block",
    "parse_agent_output_json",
    "sanitize_news_text",
]
