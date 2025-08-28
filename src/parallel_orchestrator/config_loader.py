#!/usr/bin/env python3
"""
config_loader.py - Configuration loading from YAML files
Extracted from parallel_agents_ml.py lines 118-219
"""

import yaml
import logging
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


def load_configs(coder_config: str = "coder_agent_config.yaml",
                 pe_config: str = "pe_agent_config.yaml",
                 base_path: Optional[Path] = None) -> tuple:
    """
    Load Coder and PE agent configurations from YAML files.
    
    Args:
        coder_config: Path to Coder agent YAML configuration file
        pe_config: Path to PE agent YAML configuration file
        base_path: Base path for config files (defaults to parent of __file__)
        
    Returns:
        Tuple of (coder_config_dict, pe_config_dict, coder_config_path, pe_config_path)
    """
    # Convert to Path objects
    coder_config = Path(coder_config)
    pe_config = Path(pe_config)
    
    # If paths are not absolute, make them relative to current working directory
    if not coder_config.is_absolute():
        coder_config_path = Path.cwd() / coder_config
    else:
        coder_config_path = coder_config
    
    if not coder_config_path.exists():
        raise FileNotFoundError(f"Coder configuration file not found: {coder_config_path}")
    
    with open(coder_config_path, 'r') as f:
        coder_config_data = yaml.safe_load(f)
    
    # Load PE agent configuration from YAML
    # If path is not absolute, make it relative to current working directory
    if not pe_config.is_absolute():
        pe_config_path = Path.cwd() / pe_config
    else:
        pe_config_path = pe_config
    
    if not pe_config_path.exists():
        raise FileNotFoundError(f"PE configuration file not found: {pe_config_path}")
    
    with open(pe_config_path, 'r') as f:
        pe_config_data = yaml.safe_load(f)
    
    # Log loaded configurations for transparency
    logger.info(f"📚 Loaded Coder config from: {coder_config}")
    logger.info(f"📚 Loaded PE config from: {pe_config}")
    logger.info(f"🎯 Coder Agent: {coder_config_data['agent']['name']}")
    logger.info(f"🎯 PE Agent: {pe_config_data['agent']['name']}")
    
    return coder_config_data, pe_config_data, coder_config_path, pe_config_path


def get_default_polling_config() -> Dict[str, Any]:
    """
    Get default polling configuration.
    From lines 209-218 of original file.
    """
    return {
        'enabled': False,
        'interval': 1.0,
        'timeout': 3600,
        'max_retries': 3,
        'retry_delay': 5.0,
        'pe_delay': 3.0
    }