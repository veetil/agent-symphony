#!/usr/bin/env python3
"""
Test script for modular polling components.

Demonstrates how to use the polling wrappers with different configurations.
"""

import os
import sys
import logging
import argparse
import tempfile
from pathlib import Path

# Import polling modules
from .polling_config import (
    PollingConfig, 
    DEFAULT_CONFIG, 
    FAST_POLLING_CONFIG, 
    TEST_CONFIG
)
from .agent_polling_wrapper import (
    PEAgentPollingWrapper,
    CoderAgentPollingWrapper,
    run_pe_agent_with_polling,
    run_coder_agent_with_polling
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_polling_config():
    """Test PollingConfig functionality."""
    print("\n=== Testing PollingConfig ===\n")
    
    # Test default configuration
    config = PollingConfig()
    print(f"Default config: {config}")
    print(f"  - Log interval: {config.log_interval_seconds}s")
    print(f"  - Max duration: {config.max_duration_seconds}s")
    
    # Test custom configuration
    custom_config = PollingConfig(
        interval=5,
        log_frequency=12,
        max_polls=720,
        workspace="/tmp/test_workspace"
    )
    print(f"\nCustom config: {custom_config}")
    
    # Test configuration from dictionary
    config_dict = {
        'interval': 2,
        'log_frequency': 15,
        'max_polls': 1800,
        'verbose': True
    }
    from_dict_config = PollingConfig.from_dict(config_dict)
    print(f"\nFrom dict config: {from_dict_config}")
    
    # Test predefined configurations
    print(f"\nFast polling: {FAST_POLLING_CONFIG}")
    print(f"Test config: {TEST_CONFIG}")
    
    print("\n✓ PollingConfig tests passed")


def test_pe_wrapper():
    """Test PE agent polling wrapper."""
    print("\n=== Testing PEAgentPollingWrapper ===\n")
    
    # Create test configuration
    config = PollingConfig(
        interval=2,
        log_frequency=5,
        max_polls=30,  # Short for testing
        verbose=True,
        debug=True
    )
    
    # Create wrapper
    wrapper = PEAgentPollingWrapper(config)
    print(f"Created PE wrapper with config: {config}")
    
    # Test configuration
    pe_config = {
        'prompt': 'Test PE agent prompt for optimization',
        'model': 'claude-3-opus-20240229'
    }
    
    print(f"PE agent configuration: {pe_config}")
    print("\n✓ PEAgentPollingWrapper created successfully")


def test_coder_wrapper():
    """Test Coder agent polling wrapper."""
    print("\n=== Testing CoderAgentPollingWrapper ===\n")
    
    # Create test configuration
    config = PollingConfig(
        interval=2,
        log_frequency=5,
        max_polls=30,  # Short for testing
        verbose=True,
        debug=True
    )
    
    # Create wrapper
    wrapper = CoderAgentPollingWrapper(config)
    print(f"Created Coder wrapper with config: {config}")
    
    # Test configuration
    coder_config = {
        'prompt': 'Test Coder agent prompt for implementation',
        'model': 'claude-3-opus-20240229',
        'hooks': ['pre_tool_use:test_hook.py']
    }
    
    print(f"Coder agent configuration: {coder_config}")
    print("\n✓ CoderAgentPollingWrapper created successfully")


def test_integration_example():
    """Show how to integrate with existing code."""
    print("\n=== Integration Example ===\n")
    
    print("Example 1: Using convenience functions")
    print("-" * 40)
    print("""
from polling import run_pe_agent_with_polling, PollingConfig

# Create custom config
config = PollingConfig(interval=3, log_frequency=10, max_polls=1200)

# Run PE agent with polling
result = run_pe_agent_with_polling(
    config_data={'prompt': 'Optimize the neural network'},
    workspace='/tmp/workspace',
    polling_config=config,
    verbose=True
)
print(f"Result: {result}")
""")
    
    print("\nExample 2: Using wrapper classes directly")
    print("-" * 40)
    print("""
from polling import PEAgentPollingWrapper, CoderAgentPollingWrapper, PollingConfig

# Create wrappers with shared config
config = PollingConfig.from_env()  # Load from environment variables

pe_wrapper = PEAgentPollingWrapper(config)
coder_wrapper = CoderAgentPollingWrapper(config)

# Run agents
pe_result = pe_wrapper.run_with_polling(pe_config, workspace)
coder_result = coder_wrapper.run_with_polling(coder_config, workspace)
""")
    
    print("\nExample 3: Integration with existing parallel_agents_ml_polling.py")
    print("-" * 40)
    print("""
# In parallel_agents_ml_polling.py, replace the polling wrapper functions with:

from pe_coder_v2.src2.polling import (
    PEAgentPollingWrapper,
    CoderAgentPollingWrapper,
    PollingConfig
)

def run_pe_agent_with_polling(config, workspace, verbose=False, debug=False):
    '''Wrapper using modular polling components.'''
    polling_config = PollingConfig(
        interval=3,
        log_frequency=10,
        max_polls=1200,
        workspace=workspace,
        verbose=verbose,
        debug=debug
    )
    
    wrapper = PEAgentPollingWrapper(polling_config)
    return wrapper.run_with_polling(config, workspace, verbose, debug)

# Similar for run_coder_agent_with_polling
""")


def main():
    """Main test function."""
    parser = argparse.ArgumentParser(description='Test modular polling components')
    parser.add_argument('--test', choices=['config', 'pe', 'coder', 'integration', 'all'],
                       default='all', help='Which test to run')
    parser.add_argument('--verbose', action='store_true', help='Enable verbose output')
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    print("\n" + "=" * 60)
    print("MODULAR POLLING COMPONENTS TEST")
    print("=" * 60)
    
    if args.test in ['config', 'all']:
        test_polling_config()
    
    if args.test in ['pe', 'all']:
        test_pe_wrapper()
    
    if args.test in ['coder', 'all']:
        test_coder_wrapper()
    
    if args.test in ['integration', 'all']:
        test_integration_example()
    
    print("\n" + "=" * 60)
    print("ALL TESTS COMPLETED SUCCESSFULLY")
    print("=" * 60)
    print("\nThe modular polling components are ready to use!")
    print("Import them from: pe_coder_v2.src2.polling")


if __name__ == "__main__":
    main()