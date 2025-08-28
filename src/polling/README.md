# Modular Polling Components

This module provides a clean, modular implementation of polling wrappers for PE and Coder agents, following the minimal polling plan from `poll_minimal_polling/2_polling_loop.md`.

## Overview

The polling module consists of three main components:

1. **`polling_config.py`** - Configuration management for polling behavior
2. **`agent_polling_wrapper.py`** - Base and specialized polling wrappers
3. **`test_polling_modules.py`** - Test script and usage examples

## Features

- ✅ **Modular Design**: Clean separation of concerns with base classes and specialized implementations
- ✅ **Session Management**: Automatic capture and management of Claude session IDs
- ✅ **Redis Integration**: Built-in Redis queue polling with configurable intervals
- ✅ **JSONL Output**: Continuous appending to JSONL files for agent communication
- ✅ **Configurable Behavior**: Flexible configuration through classes, dictionaries, or environment variables
- ✅ **Graceful Termination**: Support for termination signals and clean shutdown
- ✅ **Comprehensive Logging**: Detailed logging with configurable verbosity

## Installation

The module is designed to work within the `pe_coder_v2/src2` directory structure. No additional installation is required beyond the existing project dependencies.

## Quick Start

### Basic Usage

```python
from pe_coder_v2.src2.polling import (
    PollingConfig,
    PEAgentPollingWrapper,
    CoderAgentPollingWrapper
)

# Create configuration
config = PollingConfig(
    interval=3,           # Poll every 3 seconds
    log_frequency=10,     # Log status every 30 seconds
    max_polls=1200,       # Maximum 1 hour of polling
    redis_db=15          # Use Redis DB 15
)

# Create wrappers
pe_wrapper = PEAgentPollingWrapper(config)
coder_wrapper = CoderAgentPollingWrapper(config)

# Run agents with polling
pe_result = pe_wrapper.run_with_polling(
    config_data={'prompt': 'Optimize the implementation'},
    workspace='/tmp/workspace',
    verbose=True
)

coder_result = coder_wrapper.run_with_polling(
    config_data={'prompt': 'Implement the feature'},
    workspace='/tmp/workspace',
    verbose=True
)
```

### Using Convenience Functions

```python
from pe_coder_v2.src2.polling import (
    run_pe_agent_with_polling,
    run_coder_agent_with_polling,
    PollingConfig
)

# Run with default configuration
result = run_pe_agent_with_polling(
    config_data={'prompt': 'Review and optimize'},
    workspace='/tmp/workspace'
)

# Run with custom configuration
custom_config = PollingConfig(interval=5, max_polls=600)
result = run_coder_agent_with_polling(
    config_data={'prompt': 'Implement solution'},
    workspace='/tmp/workspace',
    polling_config=custom_config
)
```

## Configuration

### PollingConfig Class

The `PollingConfig` class provides comprehensive configuration options:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `interval` | 3 | Seconds between polling attempts |
| `log_frequency` | 10 | Number of polls between status logs |
| `max_polls` | 1200 | Maximum polling attempts (1 hour default) |
| `redis_url` | `redis://localhost:6379` | Redis connection URL |
| `redis_db` | 15 | Redis database number (MUST match hook scripts) |
| `workspace` | None | Workspace directory path |
| `verbose` | False | Enable verbose logging |
| `debug` | False | Enable debug logging |
| `session_timeout` | 300 | Timeout for session operations |

### Configuration Methods

1. **Direct instantiation**:
```python
config = PollingConfig(interval=5, max_polls=600)
```

2. **From dictionary**:
```python
config_dict = {'interval': 5, 'max_polls': 600}
config = PollingConfig.from_dict(config_dict)
```

3. **From environment variables**:
```python
# Set environment variables:
# POLLING_INTERVAL=5
# POLLING_MAX_POLLS=600
config = PollingConfig.from_env()
```

### Predefined Configurations

```python
from pe_coder_v2.src2.polling.polling_config import (
    DEFAULT_CONFIG,      # Standard 3s interval, 1 hour max
    FAST_POLLING_CONFIG, # 1s interval, 1 hour max
    SLOW_POLLING_CONFIG, # 10s interval, 1 hour max
    TEST_CONFIG         # 1s interval, 1 minute max, verbose
)
```

## Integration with Existing Code

### Replacing Inline Polling Functions

If you have existing polling functions in `parallel_agents_ml_polling.py`, you can replace them with the modular components:

```python
# Old inline function
def run_pe_agent_with_polling(config, workspace, verbose=False, debug=False):
    # ... 100+ lines of polling logic ...
    pass

# New modular approach
from pe_coder_v2.src2.polling import PEAgentPollingWrapper, PollingConfig

def run_pe_agent_with_polling(config, workspace, verbose=False, debug=False):
    """Wrapper using modular polling components."""
    polling_config = PollingConfig(
        workspace=workspace,
        verbose=verbose,
        debug=debug
    )
    wrapper = PEAgentPollingWrapper(polling_config)
    return wrapper.run_with_polling(config, workspace, verbose, debug)
```

## Architecture

### Class Hierarchy

```
PollingWrapper (ABC)
├── PEAgentPollingWrapper
└── CoderAgentPollingWrapper

SessionCapture
PollingConfig
```

### Key Components

1. **PollingWrapper**: Abstract base class providing common polling logic
   - Session management
   - Redis queue polling
   - Termination checking
   - Resume command building

2. **PEAgentPollingWrapper**: Specialized for PE agent
   - PE-specific initial execution
   - Performance review prompts

3. **CoderAgentPollingWrapper**: Specialized for Coder agent
   - Coder-specific initial execution
   - Hook support for feedback injection

4. **SessionCapture**: Utility class for extracting session IDs from JSONL

## Testing

Run the test script to verify the installation:

```bash
# Test all components
python pe_coder_v2/src2/polling/test_polling_modules.py

# Test specific component
python pe_coder_v2/src2/polling/test_polling_modules.py --test config

# Enable verbose output
python pe_coder_v2/src2/polling/test_polling_modules.py --verbose
```

## Important Notes

### Critical Configuration

1. **Redis DB Number**: The `redis_db` parameter MUST match the DB used by hook scripts (default: 15)
2. **Session Management**: Session IDs are captured FROM Claude, not assigned by the wrapper
3. **JSONL Format**: Both agents MUST use `--output-format stream-json`

### Polling Behavior

- Initial agent execution runs first
- Polling begins after initial execution completes
- Each task execution resumes the session with a new prompt
- Session IDs are updated after each resume
- Polling continues until max_polls reached or termination signal received

### Error Handling

- Redis connection failures are logged but don't stop polling
- Failed resume operations keep the current session ID
- Keyboard interrupts trigger graceful shutdown

## Troubleshooting

### Common Issues

1. **No session ID captured**: Ensure Claude CLI is properly configured and returns JSONL output
2. **Redis connection failed**: Check Redis is running and accessible at configured URL
3. **Tasks not being processed**: Verify Redis DB number matches between wrapper and hook scripts
4. **JSONL files not created**: Ensure workspace/communication directory exists and is writable

### Debug Mode

Enable debug logging for detailed troubleshooting:

```python
config = PollingConfig(verbose=True, debug=True)
# or
logging.basicConfig(level=logging.DEBUG)
```

## License

This module is part of the PE-Coder v2 system and follows the project's licensing terms.