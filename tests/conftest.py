"""Shared fixtures. All data is synthetic; nothing touches the network."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components from the import path."""
    yield
