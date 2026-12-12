"""Key Vault control-plane API versions must outlive the 2027-02-27 retirement."""

import re
from pathlib import Path

INFRASTRUCTURE = Path(__file__).resolve().parents[2] / "infrastructure"
KEY_VAULT_PIN = re.compile(r"'Microsoft\.KeyVault/[\w/]+@([^']+)'")


def test_key_vault_control_plane_api_survives_the_2027_retirement():
    pins = [
        (path.name, version)
        for path in sorted(INFRASTRUCTURE.rglob("*.bicep"))
        for version in KEY_VAULT_PIN.findall(path.read_text(encoding="utf-8"))
    ]

    assert pins, "expected the Key Vault resource in infrastructure/"
    retiring = [
        (name, version)
        for name, version in pins
        if version < "2026-02-01" or "preview" in version
    ]
    assert retiring == []
