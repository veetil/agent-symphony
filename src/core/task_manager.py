"""Task Manager for PE-Coder system."""

from typing import Optional, List, Dict, Any
from datetime import datetime
import json
import logging
import sys
import os

# Import from sibling and parent modules
from core.redis_utils import RedisClient
from models.task import Task


class TaskManager:
    """Manage task queue operations."""
    
    def __init__(self, redis_client: Optional[RedisClient] = None):
        """Initialize TaskManager with Redis client."""
        self.redis = redis_client or RedisClient()
        self.logger = logging.getLogger(__name__)
        
        # Define the task queue name
        self.task_queue = "coder_agent:tasks"
        
        # Configure logging if not already configured
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
    
    def create_task(
        self,
        task_type: str,
        task_data: Dict[str, Any],
        hook_eligible: bool = False,
        session_id: Optional[str] = None,
        parent_task_id: Optional[str] = None,
        priority: int = 0,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Task:
        """Create and enqueue a new task."""
        task = Task(
            type=task_type,
            data=task_data,
            hook_eligible=hook_eligible,
            session_id=session_id,
            parent_task_id=parent_task_id,
            priority=priority,
            metadata=metadata or {}
        )
        
        # Enqueue to single queue
        task_dict = task.to_dict()
        if self.redis.enqueue_task(task_dict):
            self.logger.info(f"Created task {task.id} (type={task_type}, hook={hook_eligible})")
            
            # Store task metadata in Redis hash for tracking
            task_key = f"task:{task.id}"
            self.redis.client.hset(task_key, mapping={
                'id': task.id,
                'type': task_type,
                'status': task.status,
                'created_at': task.created_at,
                'session_id': session_id or '',
                'parent_task_id': parent_task_id or '',
                'hook_eligible': str(hook_eligible)
            })
            
            return task
        else:
            raise Exception(f"Failed to enqueue task {task.id}")
    
    def get_next_task(self, timeout: int = 600) -> Optional[Task]:
        """Get next task from queue (blocking)."""
        task_data = self.redis.dequeue_task(timeout=timeout)
        if task_data:
            task = Task.from_dict(task_data)
            
            # Update task status in Redis
            task_key = f"task:{task.id}"
            self.redis.client.hset(task_key, 'status', 'IN_PROGRESS')
            self.redis.client.hset(task_key, 'updated_at', datetime.utcnow().isoformat())
            
            self.logger.info(f"Retrieved task {task.id} (type={task.type})")
            return task
        return None
    
    def get_hook_eligible_task(self) -> Optional[Task]:
        """Find and extract hook-eligible task for priority processing."""
        # Scan queue for hook-eligible tasks
        all_tasks = self.redis.client.lrange(self.task_queue, 0, -1)
        
        for task_json in all_tasks:
            try:
                task_data = json.loads(task_json)
                if task_data.get('hook_eligible', False):
                    # Remove from queue
                    removed = self.redis.client.lrem(self.task_queue, 1, task_json)
                    if removed > 0:
                        task = Task.from_dict(task_data)
                        
                        # Update task status
                        task_key = f"task:{task.id}"
                        self.redis.client.hset(task_key, 'status', 'IN_PROGRESS')
                        self.redis.client.hset(task_key, 'updated_at', datetime.utcnow().isoformat())
                        
                        self.logger.info(f"Extracted hook-eligible task {task.id}")
                        return task
            except json.JSONDecodeError:
                continue
        
        return None
    
    def complete_task(self, task_id: str, result: Dict[str, Any]) -> bool:
        """Mark task as completed with result."""
        result_key = f"pe_coder:result:{task_id}"
        task_key = f"task:{task_id}"
        
        # Store result
        result_data = {
            'task_id': task_id,
            'result': json.dumps(result),
            'completed_at': datetime.utcnow().isoformat()
        }
        
        # Update task status
        pipe = self.redis.client.pipeline()
        pipe.hset(result_key, mapping=result_data)
        pipe.hset(task_key, 'status', 'COMPLETED')
        pipe.hset(task_key, 'completed_at', datetime.utcnow().isoformat())
        results = pipe.execute()
        
        success = all(results)
        if success:
            self.logger.info(f"Completed task {task_id}")
        return success
    
    def fail_task(self, task_id: str, error: str) -> bool:
        """Mark task as failed with error."""
        task_key = f"task:{task_id}"
        error_key = f"pe_coder:error:{task_id}"
        
        # Store error
        error_data = {
            'task_id': task_id,
            'error': error,
            'failed_at': datetime.utcnow().isoformat()
        }
        
        # Update task status
        pipe = self.redis.client.pipeline()
        pipe.hset(error_key, mapping=error_data)
        pipe.hset(task_key, 'status', 'FAILED')
        pipe.hset(task_key, 'error', error)
        pipe.hset(task_key, 'updated_at', datetime.utcnow().isoformat())
        results = pipe.execute()
        
        success = all(results)
        if success:
            self.logger.error(f"Failed task {task_id}: {error}")
        return success
    
    def get_task_result(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get result of completed task."""
        result_key = f"pe_coder:result:{task_id}"
        data = self.redis.client.hgetall(result_key)
        if data and 'result' in data:
            return json.loads(data['result'])
        return None
    
    def get_task_status(self, task_id: str) -> Optional[str]:
        """Get current status of a task."""
        task_key = f"task:{task_id}"
        return self.redis.client.hget(task_key, 'status')
    
    def get_task_info(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get full task information from Redis."""
        task_key = f"task:{task_id}"
        data = self.redis.client.hgetall(task_key)
        if data:
            # Convert string booleans back to bool
            if 'hook_eligible' in data:
                data['hook_eligible'] = data['hook_eligible'].lower() == 'true'
            return data
        return None
    
    def get_queue_stats(self) -> Dict[str, Any]:
        """Get queue statistics."""
        queue_length = self.redis.client.llen(self.task_queue)
        
        # Count hook-eligible tasks
        hook_count = 0
        regular_count = 0
        all_tasks = self.redis.client.lrange(self.task_queue, 0, -1)
        
        for task_json in all_tasks:
            try:
                task_data = json.loads(task_json)
                if task_data.get('hook_eligible', False):
                    hook_count += 1
                else:
                    regular_count += 1
            except json.JSONDecodeError:
                continue
        
        # Count tasks by status
        task_keys = self.redis.client.keys("task:*")
        status_counts = {
            'PENDING': 0,
            'IN_PROGRESS': 0,
            'COMPLETED': 0,
            'FAILED': 0
        }
        
        for key in task_keys:
            status = self.redis.client.hget(key, 'status')
            if status in status_counts:
                status_counts[status] += 1
        
        return {
            'queue_length': queue_length,
            'hook_eligible_tasks': hook_count,
            'regular_tasks': regular_count,
            'tasks_by_status': status_counts,
            'total_tasks_tracked': len(task_keys)
        }
    
    def clear_queue(self) -> int:
        """Clear all tasks from the queue."""
        count = self.redis.client.llen(self.task_queue)
        self.redis.client.delete(self.task_queue)
        self.logger.info(f"Cleared {count} tasks from queue")
        return count
    
    def clear_all_task_data(self) -> Dict[str, int]:
        """Clear all task-related data from Redis."""
        # Clear queue
        queue_count = self.clear_queue()
        
        # Clear task metadata
        task_keys = self.redis.client.keys("task:*")
        task_count = len(task_keys)
        if task_keys:
            self.redis.client.delete(*task_keys)
        
        # Clear results
        result_keys = self.redis.client.keys("pe_coder:result:*")
        result_count = len(result_keys)
        if result_keys:
            self.redis.client.delete(*result_keys)
        
        # Clear errors
        error_keys = self.redis.client.keys("pe_coder:error:*")
        error_count = len(error_keys)
        if error_keys:
            self.redis.client.delete(*error_keys)
        
        self.logger.info(f"Cleared all task data: {queue_count} queue items, {task_count} tasks, "
                        f"{result_count} results, {error_count} errors")
        
        return {
            'queue_items': queue_count,
            'tasks': task_count,
            'results': result_count,
            'errors': error_count
        }
    
    def list_tasks(self, status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """List tasks with optional status filter."""
        task_keys = self.redis.client.keys("task:*")[:limit]
        tasks = []
        
        for key in task_keys:
            task_data = self.redis.client.hgetall(key)
            if task_data:
                # Filter by status if specified
                if status is None or task_data.get('status') == status:
                    # Convert string booleans
                    if 'hook_eligible' in task_data:
                        task_data['hook_eligible'] = task_data['hook_eligible'].lower() == 'true'
                    tasks.append(task_data)
        
        return tasks
    
    def get_tasks_by_session(self, session_id: str) -> List[Dict[str, Any]]:
        """Get all tasks for a specific session."""
        task_keys = self.redis.client.keys("task:*")
        tasks = []
        
        for key in task_keys:
            task_data = self.redis.client.hgetall(key)
            if task_data and task_data.get('session_id') == session_id:
                # Convert string booleans
                if 'hook_eligible' in task_data:
                    task_data['hook_eligible'] = task_data['hook_eligible'].lower() == 'true'
                tasks.append(task_data)
        
        return tasks