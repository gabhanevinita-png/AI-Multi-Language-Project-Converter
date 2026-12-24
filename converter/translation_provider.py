
from converter.gemini_client import ask_gemini


class TranslationProviderError(Exception):
    """Raised when a translation provider fails."""


class GeminiProvider:
    name = "Gemini"

    def is_available(self):
        return True

    def translate(self, prompt: str) -> str:

        if not isinstance(prompt, str) or not prompt.strip():
            raise TranslationProviderError(
                "Translation prompt cannot be empty."
            )

        try:
            result = ask_gemini(prompt)

            if not isinstance(result, str):
                raise TranslationProviderError(
                    "Gemini returned an invalid response."
                )

            result = result.strip()

            if not result:
                raise TranslationProviderError(
                    "Gemini returned empty output."
                )

            return result

        except TranslationProviderError:
            raise

        except Exception as error:
            raise TranslationProviderError(
                f"Gemini provider error: {error}"
            ) from error


class TranslationProviderManager:

    def __init__(self):

        self.providers = {
            "Gemini": GeminiProvider()
        }

        self.active_provider = None

    def register_provider(self, name, provider):

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Provider name is required.")

        if not callable(getattr(provider, "translate", None)):
            raise ValueError(
                "Provider must implement translate()."
            )

        self.providers[name] = provider

    def select_provider(self, name):

        if name not in self.providers:
            raise TranslationProviderError(
                f"Provider '{name}' is not registered."
            )

        provider = self.providers[name]

        availability_check = getattr(
            provider, "is_available", None
        )

        if callable(availability_check):
            if not availability_check():
                raise TranslationProviderError(
                    f"Provider '{name}' is unavailable."
                )

        self.active_provider = provider

    def get_available_providers(self):

        return list(self.providers.keys())

    def get_active_provider(self):

        if self.active_provider is None:
            return None

        return getattr(
            self.active_provider, "name", "Unknown"
        )

    def translate(self, prompt):

        if self.active_provider is None:
            raise TranslationProviderError(
                "No translation provider selected."
            )

        try:
            return self.active_provider.translate(prompt)

        except TranslationProviderError:
            raise

        except Exception as error:
            raise TranslationProviderError(
                f"Provider execution failed: {error}"
            ) from error


# Shared provider manager
provider_manager = TranslationProviderManager()
