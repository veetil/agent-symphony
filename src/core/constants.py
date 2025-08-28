"""Centralized constants for Agent Symphony."""

# Redis Configuration
REDIS_HOST = "localhost"
REDIS_PORT = 6379
REDIS_DB = 15

# Queue Names
CODER_QUEUE = "coder_agent:tasks"
PE_QUEUE = "pe_agent:tasks"
HOOK_QUEUE = "hook_tasks"

# Termination Keys
CODER_COMPLETE_KEY = "CODER_TASK_COMPLETE"
PE_TERMINATION_KEY = "PE_TERMINATION_SIGNAL"

# Timeouts
CLAUDE_TIMEOUT = 600  # 10 minutes
DEFAULT_POLL_INTERVAL = 10