from pathlib import Path
from types import SimpleNamespace
from typing import Any

import azure.identity
import azure.keyvault.secrets
import pytest
from azure.core.exceptions import ClientAuthenticationError

from esg_profile.config import ConfigError
from esg_profile.secrets import load_secrets

VAULT_URL = "https://example.vault.azure.net"


class FakeVault:
    """Stands in for the Azure SDK client, below pydantic-settings' real Key Vault source."""

    def __init__(self, secrets: dict[str, str]) -> None:
        self.secrets = secrets
        self.connections: list[str] = []
        self.error: Exception | None = None

    def connect(self, vault_url: str, credential: Any) -> "FakeVault":
        self.connections.append(vault_url)
        return self

    def list_properties_of_secrets(self) -> list[SimpleNamespace]:
        if self.error:
            raise self.error
        return [SimpleNamespace(name=name, enabled=True) for name in self.secrets]

    def get_secret(self, name: str) -> SimpleNamespace:
        return SimpleNamespace(value=self.secrets[name])


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    fake = FakeVault({"SERP-API-KEY": "from-vault"})
    monkeypatch.setattr(azure.keyvault.secrets, "SecretClient", fake.connect)
    monkeypatch.setattr(azure.identity, "DefaultAzureCredential", lambda: object())
    return fake


def test_lookup_order_is_environment_then_dotenv_then_vault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: FakeVault
) -> None:
    env_file = tmp_path / ".env"

    def found() -> str:
        return load_secrets(("SERP_API_KEY",), env_file)["SERP_API_KEY"].get_secret_value()

    env_file.write_text(f"AZURE_KEY_VAULT_URL={VAULT_URL}\n", encoding="utf-8")
    assert found() == "from-vault"

    env_file.write_text(
        f"AZURE_KEY_VAULT_URL={VAULT_URL}\nSERP_API_KEY=from-dotenv\n", encoding="utf-8"
    )
    assert found() == "from-dotenv"

    monkeypatch.setenv("SERP_API_KEY", "from-environment")
    assert found() == "from-environment"


def test_local_values_win_over_the_vault_when_another_secret_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, vault: FakeVault
) -> None:
    vault.secrets["KAGGLE-API-TOKEN"] = "vault-kaggle"
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", VAULT_URL)
    monkeypatch.setenv("KAGGLE_API_TOKEN", "local-kaggle")

    secrets = load_secrets(("KAGGLE_API_TOKEN", "SERP_API_KEY"), tmp_path / ".env")

    assert secrets["KAGGLE_API_TOKEN"].get_secret_value() == "local-kaggle"
    assert secrets["SERP_API_KEY"].get_secret_value() == "from-vault"


def test_blank_dotenv_value_falls_through_to_the_vault(tmp_path: Path, vault: FakeVault) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"AZURE_KEY_VAULT_URL={VAULT_URL}\nSERP_API_KEY=\nUNRELATED=1\n", encoding="utf-8"
    )

    secrets = load_secrets(("SERP_API_KEY",), env_file)

    assert secrets["SERP_API_KEY"].get_secret_value() == "from-vault"
    assert vault.connections == [VAULT_URL]


def test_vault_is_not_contacted_when_nothing_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, vault: FakeVault
) -> None:
    monkeypatch.setenv("AZURE_KEY_VAULT_URL", VAULT_URL)
    monkeypatch.setenv("KAGGLE_API_TOKEN", "k")

    assert load_secrets((), tmp_path / ".env") == {}
    assert set(load_secrets(("KAGGLE_API_TOKEN",), tmp_path / ".env")) == {"KAGGLE_API_TOKEN"}
    assert vault.connections == []


def test_every_missing_secret_is_named_without_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("KAGGLE_API_TOKEN", "do-not-print-me")

    with pytest.raises(ConfigError) as error:
        load_secrets(
            ("KAGGLE_API_TOKEN", "SERP_API_KEY", "AZURE_OPENAI_API_KEY"), tmp_path / ".env"
        )

    message = str(error.value)
    assert "AZURE_OPENAI_API_KEY" in message
    assert "SERP_API_KEY" in message
    assert "KAGGLE_API_TOKEN" not in message
    assert "do-not-print-me" not in message


def test_secret_missing_from_the_vault_too_is_named(tmp_path: Path, vault: FakeVault) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"AZURE_KEY_VAULT_URL={VAULT_URL}\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="KAGGLE_API_TOKEN"):
        load_secrets(("KAGGLE_API_TOKEN",), env_file)


def test_vault_access_failure_is_a_config_error_naming_the_vault(
    tmp_path: Path, vault: FakeVault
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"AZURE_KEY_VAULT_URL={VAULT_URL}\n", encoding="utf-8")
    vault.error = ClientAuthenticationError("run az login")

    with pytest.raises(ConfigError, match=r"example\.vault\.azure\.net.*run az login"):
        load_secrets(("SERP_API_KEY",), env_file)


def test_unknown_secret_name_is_a_programming_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="TYPO_KEY"):
        load_secrets(("TYPO_KEY",), tmp_path / ".env")


def test_secret_values_are_masked_when_printed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("KAGGLE_API_TOKEN", "do-not-print-me")

    assert "do-not-print-me" not in repr(load_secrets(("KAGGLE_API_TOKEN",), tmp_path / ".env"))
