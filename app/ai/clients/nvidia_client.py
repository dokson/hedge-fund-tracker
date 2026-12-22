from app.ai.clients.base_openai_client import OpenAIClient, OpenAIProviderConfig


class NvidiaClient(OpenAIClient):
    """
    NVIDIA client (open-weight models hosted on build.nvidia.com). Requires NVIDIA_API_KEY.

    Models marked "Free Endpoint" in the catalog are free up to about 40 requests per minute, for
    prototyping only; the models endpoint also lists others, so an id there is not proof of free
    access.
    """

    DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
    CONFIG = OpenAIProviderConfig(
        base_url="https://integrate.api.nvidia.com/v1",
        api_key_env="NVIDIA_API_KEY",
    )
