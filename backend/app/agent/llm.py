"""Select a provider on the server. Never send prompts to a backup by default."""
from langchain_groq import ChatGroq
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, InternalServerError, RateLimitError

from app.config import settings


def provider():
    if settings.llm_provider == "auto":
        return "gemini" if settings.gemini_api_key.strip() else "groq"
    return settings.llm_provider


def model_name(lightweight=False):
    if provider() == "local":
        return settings.local_chat_model
    if provider() == "gemini":
        return settings.gemini_fast_model if lightweight else settings.gemini_model
    return settings.llm_model


def configuration_error():
    if provider() == "gemini" and not settings.gemini_api_key.strip():
        return "Set GEMINI_API_KEY on the backend."
    if provider() == "groq" and not settings.groq_api_key.strip():
        return "Set GROQ_API_KEY or select Gemini and configure GEMINI_API_KEY."
    return None


def groq_client(temperature, model=None):
    return ChatGroq(model=model or settings.llm_model, temperature=temperature,
                    api_key=settings.groq_api_key, timeout=60, max_retries=1)


def get_chat_llm(temperature=0.0, model=None, *, lightweight=False):
    error = configuration_error()
    if error:
        raise ValueError(error)
    if provider() == "groq":
        return groq_client(temperature, model)
    local = provider() == "local"
    client = ChatOpenAI(
        model=model or model_name(lightweight),
        temperature=temperature,
        base_url=settings.local_chat_url if local else "https://generativelanguage.googleapis.com/v1beta/openai/",
        api_key="local" if local else settings.gemini_api_key,
        timeout=100, max_retries=0 if local else 1, max_tokens=400 if local else 1024 if settings.demo_repository else None,
    )
    if not local and settings.enable_groq_fallback and settings.groq_api_key.strip():
        return client.with_fallbacks(
            [groq_client(temperature)],
            exceptions_to_handle=(APIConnectionError, RateLimitError, InternalServerError),
        )
    return client
