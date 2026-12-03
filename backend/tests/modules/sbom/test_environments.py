import pytest

from app.modules.sbom.services.environments import is_production_environment


@pytest.mark.parametrize("name", ["production", "production-eu", "production-eu-1"])
def test_production_environment_true(name: str) -> None:
    assert is_production_environment(name) is True


@pytest.mark.parametrize(
    "name", ["Production", "prod", "staging", "preproduction", "production-", None]
)
def test_production_environment_false(name: str | None) -> None:
    assert is_production_environment(name) is False
