"""
Polling configuration module.

Provides configuration classes for agent polling behavior with sensible defaults
and validation.
"""

import os
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from pathlib import Path


@dataclass
class PollingConfig:
    """
    Configuration for agent polling behavior.
    
    Attributes:
        interval: Time in seconds between polling attempts (default: 3)
        log_frequency: Number of polls between status logs (default: 10, i.e., every 30 seconds)
        max_polls: Maximum number of polling attempts before timeout (default: 1200, i.e., 1 hour)
        redis_url: Redis connection URL (default: redis://localhost:6379)
        redis_db: Redis database number (default: 15 for consistency with existing system)
        workspace: Path to the workspace directory
        verbose: Enable verbose logging
        debug: Enable debug logging
        termination_file: Name of termination signal file (default: .terminate)
        session_timeout: Timeout for individual session operations in seconds (default: 300)
    """
    
    # Polling parameters
    interval: int = 3
    log_frequency: int = 10
    max_polls: int = 1200
    
    # Redis configuration
    redis_url: str = "redis://localhost:6379"
    redis_db: int = 15  # CRITICAL: Must match hook script DB
    
    # Workspace and paths
    workspace: Optional[str] = None
    termination_file: str = ".terminate"
    
    # Logging configuration
    verbose: bool = False
    debug: bool = False
    
    # Session management
    session_timeout: int = 300
    
    # JSONL compaction settings
    compact_threshold: int = 600_000
    compact_max_value: int = 2000
    compact_preserve_lines: int = 50
    
    # Agent-specific queue names
    queue_names: Dict[str, str] = field(default_factory=lambda: {
        'pe': 'pe_agent:tasks',
        'coder': 'coder_agent:tasks'
    })
    
    def __post_init__(self):
        """Validate and normalize configuration after initialization."""
        # Validate polling interval
        if self.interval <= 0:
            raise ValueError(f"Polling interval must be positive, got {self.interval}")
        
        # Validate log frequency
        if self.log_frequency <= 0:
            raise ValueError(f"Log frequency must be positive, got {self.log_frequency}")
        
        # Validate max polls
        if self.max_polls <= 0:
            raise ValueError(f"Max polls must be positive, got {self.max_polls}")
        
        # Normalize workspace path
        if self.workspace:
            self.workspace = str(Path(self.workspace).resolve())
    
    @property
    def log_interval_seconds(self) -> int:
        """Calculate actual logging interval in seconds."""
        return self.interval * self.log_frequency
    
    @property
    def max_duration_seconds(self) -> int:
        """Calculate maximum polling duration in seconds."""
        return self.interval * self.max_polls
    
    @property
    def termination_path(self) -> Optional[str]:
        """Get full path to termination signal file."""
        if self.workspace:
            return os.path.join(self.workspace, self.termination_file)
        return self.termination_file
    
    def get_queue_name(self, agent_type: str) -> str:
        """
        Get the Redis queue name for a specific agent type.
        
        Args:
            agent_type: Type of agent ('pe' or 'coder')
            
        Returns:
            Queue name for the agent
            
        Raises:
            ValueError: If agent type is not recognized
        """
        if agent_type not in self.queue_names:
            raise ValueError(f"Unknown agent type: {agent_type}. Must be one of {list(self.queue_names.keys())}")
        return self.queue_names[agent_type]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary for serialization."""
        return {
            'interval': self.interval,
            'log_frequency': self.log_frequency,
            'max_polls': self.max_polls,
            'redis_url': self.redis_url,
            'redis_db': self.redis_db,
            'workspace': self.workspace,
            'verbose': self.verbose,
            'debug': self.debug,
            'termination_file': self.termination_file,
            'session_timeout': self.session_timeout,
            'compact_threshold': self.compact_threshold,
            'compact_max_value': self.compact_max_value,
            'compact_preserve_lines': self.compact_preserve_lines,
            'queue_names': self.queue_names,
            'log_interval_seconds': self.log_interval_seconds,
            'max_duration_seconds': self.max_duration_seconds
        }
    
    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any]) -> 'PollingConfig':
        """
        Create PollingConfig from dictionary.
        
        Args:
            config_dict: Dictionary with configuration values
            
        Returns:
            PollingConfig instance
        """
        # Filter out computed properties
        valid_fields = {
            'interval', 'log_frequency', 'max_polls', 'redis_url', 'redis_db',
            'workspace', 'verbose', 'debug', 'termination_file', 'session_timeout',
            'compact_threshold', 'compact_max_value', 'compact_preserve_lines', 'queue_names'
        }
        
        filtered_dict = {k: v for k, v in config_dict.items() if k in valid_fields}
        return cls(**filtered_dict)
    
    @classmethod
    def from_env(cls, prefix: str = "POLLING_") -> 'PollingConfig':
        """
        Create PollingConfig from environment variables.
        
        Environment variables should be prefixed with the given prefix.
        For example: POLLING_INTERVAL=5, POLLING_MAX_POLLS=2000
        
        Args:
            prefix: Prefix for environment variables
            
        Returns:
            PollingConfig instance with values from environment
        """
        config_dict = {}
        
        # Map environment variables to config fields
        env_mapping = {
            'INTERVAL': ('interval', int),
            'LOG_FREQUENCY': ('log_frequency', int),
            'MAX_POLLS': ('max_polls', int),
            'REDIS_URL': ('redis_url', str),
            'REDIS_DB': ('redis_db', int),
            'WORKSPACE': ('workspace', str),
            'VERBOSE': ('verbose', lambda x: x.lower() in ('true', '1', 'yes')),
            'DEBUG': ('debug', lambda x: x.lower() in ('true', '1', 'yes')),
            'TERMINATION_FILE': ('termination_file', str),
            'SESSION_TIMEOUT': ('session_timeout', int),
            'COMPACT_THRESHOLD': ('compact_threshold', int),
            'COMPACT_MAX_VALUE': ('compact_max_value', int)
        }
        
        for env_key, (field_name, converter) in env_mapping.items():
            env_var = f"{prefix}{env_key}"
            value = os.environ.get(env_var)
            if value is not None:
                try:
                    config_dict[field_name] = converter(value)
                except (ValueError, TypeError) as e:
                    raise ValueError(f"Invalid value for {env_var}: {value}") from e
        
        return cls(**config_dict)
    
    def __str__(self) -> str:
        """String representation of configuration."""
        return (
            f"PollingConfig("
            f"interval={self.interval}s, "
            f"log_every={self.log_interval_seconds}s, "
            f"max_duration={self.max_duration_seconds}s, "
            f"redis={self.redis_url}/db{self.redis_db}, "
            f"workspace={self.workspace or 'None'}"
            f")"
        )


# Default configurations for different scenarios
DEFAULT_CONFIG = PollingConfig()

FAST_POLLING_CONFIG = PollingConfig(
    interval=1,
    log_frequency=30,  # Log every 30 seconds
    max_polls=3600      # 1 hour max
)

SLOW_POLLING_CONFIG = PollingConfig(
    interval=10,
    log_frequency=6,   # Log every minute
    max_polls=360      # 1 hour max
)

TEST_CONFIG = PollingConfig(
    interval=1,
    log_frequency=5,
    max_polls=60,       # 1 minute max for testing
    verbose=True,
    debug=True
)