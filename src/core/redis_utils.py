#!/usr/bin/env python3
"""
Redis utilities based on tested patterns from examples.
All these patterns have been verified in examples 01, 03, 04.
"""

import redis
import json
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime

class RedisConnection:
    """Redis connection manager based on tested patterns."""
    
    def __init__(self, host='localhost', port=6379, db=15):
        """
        Initialize Redis connection.
        Default to DB 15 which is used in all tested examples.
        """
        self.host = host
        self.port = port
        self.db = db
        self.client = None
        
    def connect(self) -> Tuple[bool, Optional[redis.Redis]]:
        """
        Connect to Redis - pattern from 01_redis_connection.py
        Returns (success, client) tuple.
        """
        try:
            self.client = redis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                decode_responses=True
            )
            
            # Test connection
            response = self.client.ping()
            return True, self.client
            
        except redis.ConnectionError as e:
            print(f"❌ Cannot connect to Redis: {e}")
            return False, None
    
    def clear_test_keys(self, patterns: List[str] = None) -> int:
        """
        Clear test keys - pattern from 03_task_queue_manager.py
        """
        if not self.client:
            return 0
            
        if patterns is None:
            patterns = ["task:*", "queue:*", "session:*", "pe_coder:*"]
        
        test_keys = []
        for pattern in patterns:
            test_keys.extend(self.client.keys(pattern))
        
        if test_keys:
            self.client.delete(*test_keys)
            return len(test_keys)
        return 0


class TaskQueue:
    """
    Task queue operations based on tested patterns from examples.
    Uses patterns from 03_task_queue_manager.py and 04_session_management.py
    """
    
    def __init__(self, redis_client: redis.Redis):
        """Initialize with Redis client."""
        self.client = redis_client
        
    def create_task(self, task_id: str, task_data: Dict[str, Any]) -> bool:
        """
        Create a task with metadata - pattern from 03_task_queue_manager.py
        """
        try:
            task_key = f"task:{task_id}"
            
            # Ensure required fields
            task_data['task_id'] = task_id
            task_data['created_at'] = task_data.get('created_at', datetime.now().isoformat())
            task_data['status'] = task_data.get('status', 'PENDING')
            
            # Convert complex fields to JSON strings
            if 'metadata' in task_data and isinstance(task_data['metadata'], dict):
                task_data['metadata'] = json.dumps(task_data['metadata'])
            
            # Store in Redis hash
            self.client.hset(task_key, mapping=task_data)
            return True
            
        except Exception as e:
            print(f"❌ Failed to create task: {e}")
            return False
    
    def enqueue_task(self, queue_name: str, task_id: str) -> bool:
        """
        Enqueue task ID to queue - pattern from 03_task_queue_manager.py
        Uses LPUSH for FIFO ordering.
        """
        try:
            # Ensure queue name has proper prefix
            if not queue_name.startswith("queue:"):
                queue_name = f"queue:{queue_name}"
            
            # LPUSH for FIFO (BRPOP will get oldest first)
            self.client.lpush(queue_name, task_id)
            return True
            
        except Exception as e:
            print(f"❌ Failed to enqueue task: {e}")
            return False
    
    def dequeue_task(self, queue_name: str, timeout: int = 0) -> Optional[str]:
        """
        Dequeue task from queue - pattern from 03_task_queue_manager.py
        Uses BRPOP for blocking dequeue.
        """
        try:
            # Ensure queue name has proper prefix
            if not queue_name.startswith("queue:"):
                queue_name = f"queue:{queue_name}"
            
            result = self.client.brpop(queue_name, timeout=timeout)
            if result:
                _, task_id = result
                return task_id
            return None
            
        except Exception as e:
            print(f"❌ Failed to dequeue task: {e}")
            return None
    
    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        Get task metadata - pattern from 03_task_queue_manager.py
        """
        try:
            task_key = f"task:{task_id}"
            task_data = self.client.hgetall(task_key)
            
            if task_data:
                # Parse JSON fields if present
                if 'metadata' in task_data:
                    try:
                        task_data['metadata'] = json.loads(task_data['metadata'])
                    except:
                        pass
                return task_data
            return None
            
        except Exception as e:
            print(f"❌ Failed to get task: {e}")
            return None
    
    def update_task_status(self, task_id: str, status: str) -> bool:
        """
        Update task status - pattern from 04_session_management.py
        """
        try:
            task_key = f"task:{task_id}"
            self.client.hset(task_key, "status", status)
            self.client.hset(task_key, "updated_at", datetime.now().isoformat())
            return True
            
        except Exception as e:
            print(f"❌ Failed to update task status: {e}")
            return False


class HookTaskQueue(TaskQueue):
    """
    Extended task queue with hook-eligible support.
    Based on patterns from 09_hook_injection.py and 10_hook_system_demo.py
    """
    
    def create_hook_eligible_task(self, task_id: str, message: str,
                                  task_type: str = "PE_TASK") -> bool:
        """
        Create a hook-eligible task.
        """
        task_data = {
            "task_id": task_id,
            "message": message,
            "type": task_type,
            "hook_eligible": "true",  # Store as string for Redis
            "status": "PENDING",
            "created_at": datetime.now().isoformat()
        }
        
        # Create task metadata
        if not self.create_task(task_id, task_data):
            return False
        
        # Enqueue to coder agent tasks queue (used by hooks)
        return self.enqueue_task("coder_agent:tasks", json.dumps(task_data))
    
    def get_hook_eligible_task(self, timeout: int = 1) -> Optional[Dict[str, Any]]:
        """
        Get a hook-eligible task from queue.
        Returns None if task is not hook-eligible (returns it to queue).
        """
        # Use coder_agent:tasks queue for hooks
        result = self.client.brpop("coder_agent:tasks", timeout=timeout)
        
        if not result:
            return None
        
        _, task_json = result
        
        try:
            task = json.loads(task_json)
            
            # Check if hook-eligible
            if task.get("hook_eligible") != "true":
                # Not for hooks - return to queue
                self.client.lpush("coder_agent:tasks", task_json)
                return None
            
            return task
            
        except Exception as e:
            print(f"❌ Failed to parse task: {e}")
            return None


class GlobalVariableManager:
    """
    Global variable management for coordination between agents.
    Based on patterns from examples and plan requirements.
    """
    
    def __init__(self, redis_client: redis.Redis, prefix: str = "pe_coder:global:"):
        """Initialize with Redis client and prefix for global variables."""
        self.client = redis_client
        self.prefix = prefix
        
        # Common global variables
        self.CODER_TASK_COMPLETE = "CODER_TASK_COMPLETE"
        self.PE_TERMINATION_SIGNAL = "PE_TERMINATION_SIGNAL"
        self.WORKFLOW_STATUS = "WORKFLOW_STATUS"
        
    def set_global(self, key: str, value: str, ttl: Optional[int] = None) -> bool:
        """
        Set a global variable.
        
        Args:
            key: Variable name
            value: Variable value (will be converted to string)
            ttl: Optional time-to-live in seconds
        """
        try:
            full_key = f"{self.prefix}{key}"
            if ttl:
                return self.client.setex(full_key, ttl, str(value))
            else:
                return self.client.set(full_key, str(value))
        except Exception as e:
            print(f"❌ Failed to set global variable {key}: {e}")
            return False
    
    def get_global(self, key: str) -> Optional[str]:
        """
        Get a global variable value.
        
        Args:
            key: Variable name
            
        Returns:
            Variable value as string or None if not found
        """
        try:
            full_key = f"{self.prefix}{key}"
            return self.client.get(full_key)
        except Exception as e:
            print(f"❌ Failed to get global variable {key}: {e}")
            return None
    
    def delete_global(self, key: str) -> bool:
        """
        Delete a global variable.
        
        Args:
            key: Variable name
            
        Returns:
            True if deleted, False otherwise
        """
        try:
            full_key = f"{self.prefix}{key}"
            return self.client.delete(full_key) > 0
        except Exception as e:
            print(f"❌ Failed to delete global variable {key}: {e}")
            return False
    
    def exists_global(self, key: str) -> bool:
        """
        Check if a global variable exists.
        
        Args:
            key: Variable name
            
        Returns:
            True if exists, False otherwise
        """
        try:
            full_key = f"{self.prefix}{key}"
            return self.client.exists(full_key) > 0
        except Exception as e:
            print(f"❌ Failed to check global variable {key}: {e}")
            return False
    
    def set_coder_complete(self, value: bool = True) -> bool:
        """Set CODER_TASK_COMPLETE flag."""
        return self.set_global(self.CODER_TASK_COMPLETE, "1" if value else "0")
    
    def is_coder_complete(self) -> bool:
        """Check if CODER_TASK_COMPLETE is set."""
        value = self.get_global(self.CODER_TASK_COMPLETE)
        return value == "1" if value else False
    
    def set_pe_termination(self, value: bool = True) -> bool:
        """Set PE_TERMINATION_SIGNAL flag."""
        return self.set_global(self.PE_TERMINATION_SIGNAL, "1" if value else "0")
    
    def is_pe_terminating(self) -> bool:
        """Check if PE_TERMINATION_SIGNAL is set."""
        value = self.get_global(self.PE_TERMINATION_SIGNAL)
        return value == "1" if value else False
    
    def clear_workflow_flags(self) -> int:
        """Clear all workflow-related flags."""
        count = 0
        for key in [self.CODER_TASK_COMPLETE, self.PE_TERMINATION_SIGNAL, self.WORKFLOW_STATUS]:
            if self.delete_global(key):
                count += 1
        return count


class RedisClient:
    """
    Unified Redis client that combines all Redis functionality.
    This is the main interface for interacting with Redis in the PE-Coder system.
    """
    
    def __init__(self, host='localhost', port=6379, db=15):
        """Initialize Redis client with all components."""
        # Initialize connection
        self.connection = RedisConnection(host, port, db)
        success, client = self.connection.connect()
        
        if not success:
            raise ConnectionError("Failed to connect to Redis")
        
        self.client = client
        
        # Initialize managers
        self.task_queue = TaskQueue(self.client)
        self.global_vars = GlobalVariableManager(self.client)
        
        # Single queue name for task management
        self.task_queue_name = "coder_agent:tasks"
    
    def enqueue_task(self, task_data: Dict[str, Any]) -> bool:
        """Enqueue a task to the main queue."""
        try:
            # Convert to JSON and enqueue
            task_json = json.dumps(task_data)
            self.client.lpush(self.task_queue_name, task_json)
            return True
        except Exception as e:
            print(f"❌ Failed to enqueue task: {e}")
            return False
    
    def dequeue_task(self, timeout: int = 0) -> Optional[Dict[str, Any]]:
        """Dequeue a task from the main queue."""
        try:
            result = self.client.brpop(self.task_queue_name, timeout=timeout)
            if result:
                _, task_json = result
                return json.loads(task_json)
            return None
        except Exception as e:
            print(f"❌ Failed to dequeue task: {e}")
            return None
    
    def set_global(self, key: str, value: str) -> bool:
        """Set a global variable."""
        return self.global_vars.set_global(key, value)
    
    def get_global(self, key: str) -> Optional[str]:
        """Get a global variable."""
        return self.global_vars.get_global(key)
    
    def ping(self) -> bool:
        """Test Redis connection."""
        try:
            return self.client.ping()
        except:
            return False
    
    def clear_test_keys(self) -> int:
        """Clear all test keys from Redis."""
        return self.connection.clear_test_keys()
    
    def set(self, key: str, value: str) -> bool:
        """Set a key-value pair in Redis."""
        try:
            return self.client.set(key, value)
        except Exception as e:
            print(f"❌ Failed to set key {key}: {e}")
            return False
    
    def get(self, key: str) -> Optional[str]:
        """Get a value from Redis."""
        try:
            return self.client.get(key)
        except Exception as e:
            print(f"❌ Failed to get key {key}: {e}")
            return None
    
    def delete(self, *keys) -> int:
        """Delete one or more keys from Redis."""
        try:
            return self.client.delete(*keys)
        except Exception as e:
            print(f"❌ Failed to delete keys: {e}")
            return 0