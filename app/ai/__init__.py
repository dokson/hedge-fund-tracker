from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from app.ai.clients import AIClient


class ProviderSpec(NamedTuple):
    """
    A supported provider, independent of the runtime-editable models CSV.
    """

    label: str
    client_name: str

    @property
    def env_key(self) -> str:
        """
        Operator credential for this provider.
        """
        return f"{self.label.upper()}_API_KEY"

    @property
    def client(self) -> type[AIClient]:
        """
        Load the SDKs only when a caller needs a client class.
        """
        from app.ai import clients

        return getattr(clients, self.client_name)


SUPPORTED_PROVIDERS: Final = {
    spec.label.lower(): spec
    for spec in (
        ProviderSpec("Google", "GoogleAIClient"),
        ProviderSpec("Groq", "GroqClient"),
        ProviderSpec("NVIDIA", "NvidiaClient"),
        ProviderSpec("OpenRouter", "OpenRouterClient"),
        ProviderSpec("ZAI", "ZaiClient"),
    )
}
