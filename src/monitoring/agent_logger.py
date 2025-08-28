"""
Agent-specific logger with structured logging and priority tracking.
Provides dedicated log files per agent with JSONL structured logging for analysis.
"""

import logging
import asyncio
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
import json
from logging.handlers import RotatingFileHandler


class AgentLogger:
    """Dedicated logger for each agent with structured logging"""
    
    def __init__(self, agent_type: str, log_dir: str = "./logs"):
        self.agent_type = agent_type
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Create agent-specific log file
        self.log_file = self.log_dir / f"{agent_type}_{datetime.now().strftime('%Y%m%d')}.log"
        self.jsonl_file = self.log_dir / f"{agent_type}_{datetime.now().strftime('%Y%m%d')}.jsonl"
        
        # Setup standard logger
        self.logger = self._setup_logger()
        
        # Setup structured logger for JSONL
        self.structured_logger = self._setup_structured_logger()
        
    def _setup_logger(self) -> logging.Logger:
        """Setup standard text logger with rotating file handler"""
        logger = logging.getLogger(f"{self.agent_type}_agent")
        logger.setLevel(logging.DEBUG)
        
        # Remove existing handlers
        logger.handlers = []
        
        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_format = logging.Formatter(
            f'[%(asctime)s] [{self.agent_type.upper()}] [%(levelname)s] %(message)s',
            datefmt='%H:%M:%S'
        )
        console_handler.setFormatter(console_format)
        
        # File handler with rotation (10MB max, keep 5 backups)
        file_handler = RotatingFileHandler(
            self.log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        file_handler.setLevel(logging.DEBUG)
        file_format = logging.Formatter(
            '%(asctime)s | %(name)s | %(levelname)s | %(funcName)s:%(lineno)d | %(message)s'
        )
        file_handler.setFormatter(file_format)
        
        logger.addHandler(console_handler)
        logger.addHandler(file_handler)
        
        return logger
        
    def _setup_structured_logger(self) -> logging.Logger:
        """Setup JSONL structured logger for analysis"""
        logger = logging.getLogger(f"{self.agent_type}_structured")
        logger.setLevel(logging.DEBUG)
        logger.handlers = []
        
        # JSONL file handler with rotation
        jsonl_handler = RotatingFileHandler(
            self.jsonl_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        jsonl_handler.setLevel(logging.DEBUG)
        
        # Custom formatter for JSONL
        class JSONLFormatter(logging.Formatter):
            def __init__(self, agent_type):
                super().__init__()
                self.agent_type = agent_type
                
            def format(self, record):
                log_obj = {
                    'timestamp': datetime.now().isoformat(),
                    'level': record.levelname,
                    'agent': self.agent_type,
                    'function': record.funcName,
                    'line': record.lineno,
                    'message': record.getMessage()
                }
                
                # Add extra fields if present
                if hasattr(record, 'extra_data'):
                    log_obj.update(record.extra_data)
                    
                return json.dumps(log_obj)
                
        jsonl_handler.setFormatter(JSONLFormatter(self.agent_type))
        logger.addHandler(jsonl_handler)
        
        return logger
        
    def debug(self, message: str, **kwargs):
        """Log debug message"""
        self.logger.debug(message)
        if kwargs:
            self.structured_logger.debug(message, extra={'extra_data': kwargs})
            
    def info(self, message: str, **kwargs):
        """Log info message"""
        self.logger.info(message)
        if kwargs:
            self.structured_logger.info(message, extra={'extra_data': kwargs})
            
    def warning(self, message: str, **kwargs):
        """Log warning message"""
        self.logger.warning(message)
        if kwargs:
            self.structured_logger.warning(message, extra={'extra_data': kwargs})
            
    def error(self, message: str, **kwargs):
        """Log error message"""
        self.logger.error(message)
        if kwargs:
            self.structured_logger.error(message, extra={'extra_data': kwargs})
            
    def log_task(self, task: Dict[str, Any], status: str):
        """Log task processing with priority information"""
        self.info(
            f"Task {task.get('id', 'unknown')}: {status}",
            task_id=task.get('id'),
            task_type=task.get('type'),
            status=status,
            session_id=task.get('session_id'),
            priority=task.get('priority', 'medium'),
            priority_score=task.get('priority_score', 0),
            is_recurring=task.get('type') == 'recurring',
            delay_minutes=task.get('delay_minutes', 0)
        )
        
    def log_async_operation(self, operation: str, duration: float, success: bool):
        """Log async operation performance"""
        level = 'info' if success else 'warning'
        getattr(self, level)(
            f"Async operation '{operation}' took {duration:.2f}s",
            operation=operation,
            duration_ms=int(duration * 1000),
            success=success
        )
        
    def log_agent_lifecycle(self, event: str, details: Dict[str, Any]):
        """Log agent lifecycle events"""
        self.info(
            f"Agent lifecycle: {event}",
            event=event,
            end_of_task=details.get('end_of_task', False),
            needs_feedback=details.get('needs_feedback', False),
            session_id=details.get('session_id'),
            recurring_tasks_created=details.get('recurring_tasks_created', 0),
            recurring_tasks_deleted=details.get('recurring_tasks_deleted', 0)
        )
        
    def log_priority_change(self, task_id: str, old_priority: float, new_priority: float):
        """Log priority changes"""
        self.info(
            f"Priority changed for task {task_id}",
            task_id=task_id,
            old_priority=old_priority,
            new_priority=new_priority,
            priority_delta=new_priority - old_priority
        )
        
    def log_task_merge(self, merged_task_id: str, into_task_id: str, reason: str):
        """Log task merging events"""
        self.info(
            f"Task {merged_task_id} merged into {into_task_id}",
            merged_task_id=merged_task_id,
            into_task_id=into_task_id,
            merge_reason=reason,
            event_type='task_merge'
        )
        
    def log_task_deletion(self, task_id: str, reason: str):
        """Log task deletion/supersession events"""
        self.info(
            f"Task {task_id} deleted/superseded",
            task_id=task_id,
            deletion_reason=reason,
            event_type='task_deletion'
        )
        
    def log_timer_event(self, timer_type: str, delay_minutes: int, task_id: Optional[str] = None):
        """Log timer events, distinguishing between 2-minute and 5-minute timers"""
        timer_category = "short_timer" if delay_minutes <= 2 else "long_timer"
        self.info(
            f"{timer_type} timer ({delay_minutes} minutes)",
            timer_type=timer_type,
            timer_category=timer_category,
            delay_minutes=delay_minutes,
            task_id=task_id,
            event_type='timer_event'
        )
        
    def log_queue_operation(self, operation: str, queue_name: str, task_id: Optional[str] = None, **kwargs):
        """Log queue operations (enqueue, dequeue, etc.)"""
        self.debug(
            f"Queue operation: {operation} on {queue_name}",
            operation=operation,
            queue_name=queue_name,
            task_id=task_id,
            **kwargs
        )
        
    def log_session_event(self, session_id: str, event: str, **kwargs):
        """Log session-related events"""
        self.info(
            f"Session {session_id}: {event}",
            session_id=session_id,
            session_event=event,
            **kwargs
        )
        
    def log_error_with_context(self, error: Exception, context: Dict[str, Any]):
        """Log error with full context for debugging"""
        self.error(
            f"Error occurred: {str(error)}",
            error_type=type(error).__name__,
            error_message=str(error),
            context=context,
            event_type='error_with_context'
        )