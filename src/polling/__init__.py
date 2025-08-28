"""
Polling module for PE-Coder v2 system.

This module provides modular polling wrappers for agents with:
- Configurable polling intervals and timeouts
- Session management and resumption
- Redis task queue integration
- JSONL output handling
"""

from .polling_config import PollingConfig
from .agent_polling_wrapper import (
    PollingWrapper,
    PEAgentPollingWrapper,
    CoderAgentPollingWrapper
)

__all__ = [
    'PollingConfig',
    'PollingWrapper',
    'PEAgentPollingWrapper',
    'CoderAgentPollingWrapper'
]