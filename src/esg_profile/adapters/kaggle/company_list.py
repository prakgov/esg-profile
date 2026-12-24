"""Downloads the company list from a Kaggle dataset."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from pydantic import SecretStr

from esg_profile.ports import Snapshot


@dataclass(frozen=True)
class KaggleCompanyList:
    dataset: str
    token: SecretStr

    def fetch(self) -> Snapshot:
        # Imported here because kagglehub is only needed by this stage.
        import kagglehub
        import kagglehub.config

        # Passed directly, because a token from .env or Key Vault is not in the environment.
        kagglehub.config.set_kaggle_api_token(self.token.get_secret_value())
        # The dataset version is pinned, so kagglehub serves a rerun from its local cache.
        folder = Path(kagglehub.dataset_download(self.dataset))

        files = sorted(folder.rglob("*.csv"))
        if len(files) != 1:
            found = [file.name for file in files]
            raise ValueError(f"{self.dataset}: expected one CSV file, found {found}")
        return Snapshot(files[0].read_bytes(), f"kaggle:{self.dataset}", datetime.now(UTC))
