"""pytest configuration — adds auto_straddle parent to sys.path so tests can import modules directly."""
import sys
import os

# Add the auto_straddle directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import MagicMock
import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):  # pylint: disable=unused-argument
    """A stubbed `configuration` module would make is_hard_stop() a truthy MagicMock and block
    every entry. Default hardstop to off for stubs (runs after fixtures, before the test body)."""
    stubs = [sys.modules.get('configuration')] + [getattr(m, 'configuration', None) for m in list(sys.modules.values())]
    for cfg in stubs:
        if isinstance(cfg, MagicMock):
            cfg.ConfigurationLoader.is_hard_stop.return_value = False
