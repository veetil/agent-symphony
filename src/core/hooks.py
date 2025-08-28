#!/usr/bin/env python3
"""
Hook utilities based on tested patterns from examples.
Simplified and verified to work with real Claude CLI.
"""

import os
import sys
import json
from typing import Optional, Dict, Any
from pathlib import Path

# Import our tested redis utils
from core.redis_utils import RedisClient


class HookManager:
    """Manages hook scripts and configuration."""
    
    @staticmethod
    def create_pretooluse_hook(output_path: str = "/tmp/pretooluse_hook.py") -> str:
        """
        Create PreToolUse hook script based on tested patterns.
        """
        script_content = '''#!/usr/bin/env python3
"""PreToolUse hook that checks for hook-eligible tasks."""
import os
import sys
import json
import redis

# Configuration
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', 6379))
REDIS_DB = int(os.environ.get('REDIS_DB', 15))

# Get environment from Claude
session_id = os.environ.get('CLAUDE_SESSION_ID', 'unknown')
tool_name = os.environ.get('TOOL_NAME', '')

print(f"[HOOK] PreToolUse checking (tool: {tool_name})")

try:
    # Connect to Redis
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, decode_responses=True)
    
    # Check for tasks (non-blocking)
    result = r.brpop("coder_agent:tasks", timeout=1)
    
    if result:
        _, task_json = result
        task = json.loads(task_json)
        
        # Check if hook-eligible
        if task.get('hook_eligible') == 'true':
            print(f"[HOOK] ✅ FOUND HOOK-ELIGIBLE TASK: {task.get('task_id')}")
            print(f"[HOOK] Message: {task.get('message')[:100]}...")
            
            # Update status
            r.hset(f"task:{task.get('task_id')}", "status", "PROCESSING")
            
            # Print feedback for Coder
            print("\\n" + "="*80)
            print("PE FEEDBACK INJECTION")
            print("="*80)
            print(f"Task ID: {task.get('task_id')}")
            print(f"PE Says: {task.get('message')}")
            print("="*80 + "\\n")
            
            # Exit code 2 prevents tool and injects feedback
            print(f"[HOOK] 🛑 INTERRUPTING TOOL - INJECTING PE FEEDBACK")
            sys.exit(2)
        else:
            # Not hook-eligible - return to queue
            r.lpush("coder_agent:tasks", task_json)
    
except Exception as e:
    print(f"[HOOK] Error: {e}")

# Allow tool execution
sys.exit(0)
'''
        
        # Write script
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            f.write(script_content)
        os.chmod(output_path, 0o755)
        
        return output_path
    
    @staticmethod
    def create_posttooluse_hook(output_path: str = "/tmp/posttooluse_hook.py") -> str:
        """
        Create PostToolUse hook script based on tested patterns.
        """
        script_content = '''#!/usr/bin/env python3
"""PostToolUse hook that checks for hook-eligible tasks."""
import os
import sys
import json
import redis

# Configuration
REDIS_HOST = os.environ.get('REDIS_HOST', 'localhost')
REDIS_PORT = int(os.environ.get('REDIS_PORT', 6379))
REDIS_DB = int(os.environ.get('REDIS_DB', 15))

# Get environment from Claude
session_id = os.environ.get('CLAUDE_SESSION_ID', 'unknown')
tool_name = os.environ.get('TOOL_NAME', '')

print(f"[HOOK] PostToolUse executing (tool: {tool_name})")

try:
    # Connect to Redis
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, decode_responses=True)
    
    # Check for tasks
    result = r.brpop("coder_agent:tasks", timeout=1)
    
    if result:
        _, task_json = result
        task = json.loads(task_json)
        
        if task.get('hook_eligible') == 'true':
            print(f"[HOOK] ✅ Found task: {task.get('task_id')}")
            
            # Update status
            r.hset(f"task:{task.get('task_id')}", "status", "COMPLETED")
            
            print(f"[HOOK] 💉 PE FEEDBACK PROCESSED")
        else:
            # Return to queue
            r.lpush("coder_agent:tasks", task_json)
    
except Exception as e:
    print(f"[HOOK] Error: {e}")

# PostToolUse doesn't block
sys.exit(0)
'''
        
        # Write script
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            f.write(script_content)
        os.chmod(output_path, 0o755)
        
        return output_path
    
    @staticmethod
    def create_hook_config(pretool_script: str = None, 
                          posttool_script: str = None,
                          output_path: str = "/tmp/hooks.json") -> str:
        """
        Create hook configuration for Claude CLI.
        Based on tested patterns - NO --hooks flag, use environment variable.
        """
        config = {"hooks": {}}
        
        if pretool_script:
            config["hooks"]["PreToolUse"] = [
                {
                    "matcher": ".*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"python {pretool_script}"
                        }
                    ]
                }
            ]
        
        if posttool_script:
            config["hooks"]["PostToolUse"] = [
                {
                    "matcher": ".*",
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"python {posttool_script}"
                        }
                    ]
                }
            ]
        
        # Write config
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(config, f, indent=2)
        
        return output_path
    
    @staticmethod
    def setup_hook_environment(redis_host: str = "localhost",
                              redis_port: int = 6379,
                              redis_db: int = 15) -> Dict[str, str]:
        """
        Set up environment variables for hooks.
        Returns dict of environment variables.
        """
        env = {
            "REDIS_HOST": str(redis_host),
            "REDIS_PORT": str(redis_port),
            "REDIS_DB": str(redis_db)
        }
        
        # Set in current process
        for key, value in env.items():
            os.environ[key] = value
        
        return env
    
    @staticmethod
    def create_default_hooks(base_dir: str = "/tmp/pe_hooks") -> Dict[str, str]:
        """
        Create default hook setup.
        Returns paths to scripts and config.
        """
        # Create directories
        Path(f"{base_dir}/scripts").mkdir(parents=True, exist_ok=True)
        Path(f"{base_dir}/config").mkdir(parents=True, exist_ok=True)
        
        # Create scripts
        pretool = HookManager.create_pretooluse_hook(f"{base_dir}/scripts/pretooluse.py")
        posttool = HookManager.create_posttooluse_hook(f"{base_dir}/scripts/posttooluse.py")
        
        # Create config
        config = HookManager.create_hook_config(
            pretool_script=pretool,
            posttool_script=posttool,
            output_path=f"{base_dir}/config/hooks.json"
        )
        
        return {
            "pretooluse": pretool,
            "posttooluse": posttool,
            "config": config,
            "base_dir": base_dir
        }
    
    def __init__(self, redis_client: 'RedisClient'):
        """Initialize HookManager with Redis client."""
        self.redis = redis_client
    
    def set_hook_data(self, task_id: str, key: str, value: Any) -> None:
        """Store hook data for a task."""
        hook_key = f"hook:{task_id}:{key}"
        if isinstance(value, dict):
            value = json.dumps(value)
        self.redis.client.set(hook_key, value)
    
    def get_hook_data(self, task_id: str, key: str) -> Optional[Any]:
        """Retrieve hook data for a task."""
        hook_key = f"hook:{task_id}:{key}"
        value = self.redis.client.get(hook_key)
        if value:
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return None
    
    def delete_hook_data(self, task_id: str, key: str) -> None:
        """Delete hook data for a task."""
        hook_key = f"hook:{task_id}:{key}"
        self.redis.client.delete(hook_key)