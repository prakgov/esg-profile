"""Secret lookup: environment variables, then .env, then Azure Key Vault."""

from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import (
    AzureKeyVaultSettingsSource,
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from esg_profile.config import ConfigError


class _Secrets(BaseSettings):
    # Ignoring blanks lets an unfilled line copied from .env.example fall through to the vault.
    model_config = SettingsConfigDict(env_ignore_empty=True, extra="ignore")

    kaggle_username: SecretStr | None = None
    kaggle_key: SecretStr | None = None
    serpapi_api_key: SecretStr | None = None
    azure_openai_endpoint: SecretStr | None = None
    azure_openai_api_key: SecretStr | None = None


class _VaultLocation(BaseSettings):
    model_config = SettingsConfigDict(env_ignore_empty=True, extra="ignore")

    azure_key_vault_url: str | None = None


def load_secrets(required: Sequence[str], env_file: Path) -> Mapping[str, SecretStr]:
    """Return exactly the required secrets, or raise ConfigError naming every missing one.

    The vault is contacted only when something is still missing locally, so offline work and
    stages without secrets need no Azure access.
    """
    unknown = [name for name in required if name.lower() not in _Secrets.model_fields]
    if unknown:
        raise ValueError(f"undeclared secret names: {', '.join(unknown)}")

    found = _select(_Secrets(_env_file=env_file), required)
    vault_url = _VaultLocation(_env_file=env_file).azure_key_vault_url
    if len(found) < len(required) and vault_url:
        found = _select(_load_with_vault(vault_url, env_file), required)

    missing = [name for name in required if name not in found]
    if missing:
        looked_in = f"environment, {env_file}, " + (vault_url or "no Key Vault configured")
        raise ConfigError(f"missing secrets: {', '.join(missing)} (looked in: {looked_in})")
    return found


def _select(secrets: _Secrets, names: Sequence[str]) -> dict[str, SecretStr]:
    values = {name: getattr(secrets, name.lower()) for name in names}
    return {name: value for name, value in values.items() if value is not None}


def _load_with_vault(url: str, env_file: Path) -> _Secrets:
    # Imported here because the Azure SDK is slow to load and most commands never need it.
    from azure.core.exceptions import AzureError
    from azure.identity import DefaultAzureCredential

    class VaultBackedSecrets(_Secrets):
        @classmethod
        def settings_customise_sources(
            cls,
            settings_cls: type[BaseSettings],
            init_settings: PydanticBaseSettingsSource,
            env_settings: PydanticBaseSettingsSource,
            dotenv_settings: PydanticBaseSettingsSource,
            file_secret_settings: PydanticBaseSettingsSource,
        ) -> tuple[PydanticBaseSettingsSource, ...]:
            vault = AzureKeyVaultSettingsSource(
                settings_cls, url, DefaultAzureCredential(), dash_to_underscore=True
            )
            return env_settings, dotenv_settings, vault

    try:
        return VaultBackedSecrets(_env_file=env_file)
    except AzureError as error:
        raise ConfigError(f"cannot read secrets from {url}: {error}") from error
