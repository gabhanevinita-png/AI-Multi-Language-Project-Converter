
import os
from pathlib import Path
from functools import lru_cache

from dotenv import load_dotenv
from google import genai
from google.genai import types


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


REQUEST_TIMEOUT = 180000
RETRY_ATTEMPTS = 4


class GeminiClientError(Exception):
    """Raised when Gemini API requests fail."""


@lru_cache(maxsize=1)
def get_gemini_client():
    """Create and reuse one configured Gemini client."""

    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL")

    if not api_key:
        raise GeminiClientError(
            "GEMINI_API_KEY is missing from .env."
        )

    if not model:
        raise GeminiClientError(
            "GEMINI_MODEL is missing from .env."
        )

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=REQUEST_TIMEOUT,
            retry_options=types.HttpRetryOptions(
                attempts=RETRY_ATTEMPTS,
                initial_delay=2,
                exp_base=2,
                max_delay=30,
                jitter=1,
                http_status_codes=[
                    408, 429, 500, 502, 503, 504
                ]
            )
        )
    )

    return client


def get_gemini_model():
    return os.getenv("GEMINI_MODEL")


def ask_gemini(prompt: str) -> str:

    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(
            "Gemini prompt cannot be empty."
        )

    try:
        client = get_gemini_client()
        model = get_gemini_model()

        response = client.models.generate_content(
            model=model,
            contents=prompt
        )

        if not response:
            raise GeminiClientError(
                "Gemini returned no response."
            )

        generated_text = response.text

        if not generated_text or not generated_text.strip():
            raise GeminiClientError(
                "Gemini returned an empty response."
            )

        return generated_text.strip()

    except GeminiClientError:
        raise

    except Exception as error:

        error_message = str(error)
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            error_message = error_message.replace(
                api_key,
                "[REDACTED]"
            )
        error_upper = error_message.upper()

        if "429" in error_message or "RESOURCE_EXHAUSTED" in error_upper:
            message = (
                "Gemini rate limit reached. "
                "Wait before trying again."
            )

        elif "503" in error_message or "UNAVAILABLE" in error_upper:
            message = (
                "Gemini is temporarily overloaded. "
                "Please try again later."
            )

        elif "504" in error_message or "DEADLINE_EXCEEDED" in error_upper:
            message = (
                "Gemini request timed out after retries."
            )

        elif "401" in error_message or "UNAUTHENTICATED" in error_upper:
            message = (
                "Gemini authentication failed. "
                "Check your API key."
            )

        elif "403" in error_message or "PERMISSION_DENIED" in error_upper:
            message = (
                "Gemini access denied. "
                "Check your API key and model permissions."
            )

        else:
            message = f"Gemini API request failed: {error_message}"

        raise GeminiClientError(message) from error
