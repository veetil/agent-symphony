#!/usr/bin/env python3
"""Entry point for Agent Symphony."""

import sys
import os

# Add src to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

# Import and run main
from parallel_orchestrator.main import main
import asyncio

if __name__ == "__main__":
    asyncio.run(main())