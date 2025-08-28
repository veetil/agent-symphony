"""
Agent polling wrapper module.

Provides base and specialized polling wrappers for PE and Coder agents
with session management, Redis integration, JSONL output handling,
and termination signal support.
"""

import os
import sys
import json
import time
import subprocess
import logging
import redis
import threading
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List, Callable
from datetime import datetime
from pathlib import Path

# Import ClaudeExecutor for token checking and JSONEnforcer for validation
from core.claude_utils import ClaudeExecutor
from core.json_enforcer import JSONEnforcer, CODER_SCHEMA, PE_SCHEMA

from polling.polling_config import PollingConfig

# Try to import RedisClient, but fall back to direct redis if not available
try:
    from core.redis_utils import RedisClient
except ImportError:
    logger = logging.getLogger(__name__)
    logger.warning("RedisClient not found, using direct redis connection")
    RedisClient = None

# Configure logging
logger = logging.getLogger(__name__)


class SessionCapture:
    """Captures and manages session IDs from Claude JSONL output."""
    
    def __init__(self):
        self.session_id: Optional[str] = None
        self.events: List[Dict[str, Any]] = []
    
    def process_line(self, line: str) -> Optional[Dict[str, Any]]:
        """
        Process a line of JSONL output and extract session information.
        
        Args:
            line: JSONL line from Claude output
            
        Returns:
            Parsed JSON event or None if parsing fails
        """
        if not line.strip():
            return None
        
        try:
            data = json.loads(line)
            self.events.append(data)
            
            # Check for session_id in result messages (most common)
            if 'session_id' in data:
                self.session_id = data['session_id']
                logger.debug(f"Captured session_id from result: {self.session_id}")
            
            # Also check for session.update messages (alternative format)
            elif data.get('type') == 'session.update' and 'session' in data:
                session_info = data.get('session', {})
                if 'id' in session_info:
                    self.session_id = session_info['id']
                    logger.debug(f"Captured session_id from session.update: {self.session_id}")
            
            return data
        except json.JSONDecodeError:
            # Ignore non-JSON lines (could be plain text output)
            logger.debug(f"Non-JSON line (ignored): {line[:50]}...")
            return None
        except Exception as e:
            # Log but don't fail - session capture should not break the flow
            logger.debug(f"Error processing line: {e}")
            return None
    
    def get_session_id(self) -> Optional[str]:
        """Get the captured session ID."""
        return self.session_id


class PollingWrapper(ABC):
    """
    Base class for agent polling wrappers.
    
    Provides common polling logic, session management, and Redis integration.
    """
    
    def __init__(self, agent_type: str, config: PollingConfig):
        """
        Initialize polling wrapper.
        
        Args:
            agent_type: Type of agent ('pe' or 'coder')
            config: Polling configuration
        """
        self.agent_type = agent_type
        self.config = config
        self.redis_client = None
        self.session_id: Optional[str] = None
        self.jsonl_path: Optional[str] = None
        self.poll_count = 0
        self.start_time = None
        self.should_terminate = False
        self.termination_reason = None
        self._stop_event = threading.Event()  # Thread-safe stop signal
        self.enforce_json = False  # JSON enforcement flag
        
        # Initialize Redis - match the test implementation exactly
        try:
            if RedisClient:
                # Use RedisClient if available
                self.redis_client = RedisClient(db=config.redis_db)
                # Get the actual redis client for direct operations
                self.redis = self.redis_client.client
            else:
                # Fall back to direct redis connection (like test implementation)
                self.redis = redis.Redis(
                    host='localhost',
                    port=6379,
                    db=config.redis_db,
                    decode_responses=True
                )
                self.redis_client = None  # Mark that we're using direct redis
            
            logger.info(f"Connected to Redis at localhost:6379 (DB {config.redis_db})")
        except Exception as e:
            logger.warning(f"Redis not available: {e}")
            logger.info("Polling will continue without Redis support")
            self.redis_client = None
            self.redis = None
    
    @abstractmethod
    def run_initial_agent(self, config_data: Dict[str, Any], workspace: str, 
                         verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
        """
        Run the initial agent execution.
        
        Args:
            config_data: Agent configuration data
            workspace: Workspace directory path
            verbose: Enable verbose output
            debug: Enable debug output
            
        Returns:
            Result dictionary with status and session_id
        """
        pass
    def poll_redis_queue(self, queue_name: str) -> Optional[Dict[str, Any]]:
        """
        Poll Redis queue for tasks.
        
        Args:
            queue_name: Name of the Redis queue
            
        Returns:
            Task dictionary or None if no task available
        """
        if not self.redis and not self.redis_client:
            return None
        
        try:
            # Use LPOP to get task from queue - match test implementation
            redis_conn = self.redis if self.redis else self.redis_client.client
            task_data = redis_conn.lpop(queue_name)
            if task_data:
                # Handle both string and bytes responses
                if isinstance(task_data, bytes):
                    task_data = task_data.decode('utf-8')
                task = json.loads(task_data)
                logger.debug(f"Retrieved task from {queue_name}: {task.get('type', 'unknown')}")
                return task
        except Exception as e:
            logger.debug(f"Redis poll error: {e}")
        
        return None
        return None
    
    def check_termination(self) -> bool:
        """
        Check if termination signal exists.
        
        Returns:
            True if termination signal found, False otherwise
        """
        logger.info(f"[TERMINATION-CHECK-{self.agent_type}] ===== CHECKING TERMINATION =====")
        logger.info(f"[TERMINATION-CHECK-{self.agent_type}] should_terminate: {self.should_terminate}")
        logger.info(f"[TERMINATION-CHECK-{self.agent_type}] termination_reason: {self.termination_reason}")
        logger.info(f"[TERMINATION-CHECK-{self.agent_type}] poll_count: {self.poll_count}/{self.config.max_polls}")
        elapsed = time.time() - self.start_time if hasattr(self, 'start_time') else 0
        logger.info(f"[TERMINATION-CHECK-{self.agent_type}] elapsed_time: {elapsed:.1f}s/{self.config.session_timeout}s")
        
        # Check thread stop event first (for cancellation)
        if self._stop_event.is_set():
            logger.info("Stop event detected - terminating polling")
            self.should_terminate = True
            self.termination_reason = "Polling cancelled"
            return True
            
        # Check file-based termination signal
        if self.config.termination_path and os.path.exists(self.config.termination_path):
            logger.info("Termination signal file detected")
            self.should_terminate = True
            self.termination_reason = "Termination signal received"
            return True
            
        # Check Redis for termination signal
        if self.redis:
            try:
                termination_signal = self.redis.get('workflow:termination:signal')
                if termination_signal:
                    logger.info(f"Redis termination signal detected: {termination_signal}")
                    self.should_terminate = True
                    self.termination_reason = termination_signal
                    return True
            except Exception as e:
                logger.debug(f"Error checking Redis termination: {e}")
                
        return False
    
    def stop(self):
        """
        Signal the polling wrapper to stop.
        This method can be called from another thread to stop polling.
        """
        logger.info(f"Stopping {self.agent_type} polling wrapper")
        self._stop_event.set()
        self.should_terminate = True
    
    def build_resume_command(self, session_id: str, message: str) -> List[str]:
        """
        Build Claude resume command with all required flags.
        
        Args:
            session_id: Session ID to resume
            message: Message/prompt for the resumed session
            
        Returns:
            Command list for subprocess
        """
        cmd = [
            "claude",
            "-r", session_id,
            "-p", message,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        
        # Note: workspace is set via cwd parameter in subprocess, not via command flag
        # claude CLI doesn't have a --workspace option
        
        return cmd
    
    def execute_resume(self, session_id: str, task: Dict[str, Any]) -> Optional[str]:
        """
        Execute Claude resume command and capture new session ID.
        
        Args:
            session_id: Current session ID
            task: Task to execute
            
        Returns:
            New session ID or None if execution fails
        """
        # Extract message from task - check both top-level and nested in 'data'
        # Hook-eligible tasks have message in data field, normal tasks at top level
        logger.debug(f"[DIAGNOSTIC] Task structure keys: {list(task.keys())}")
        logger.debug(f"[DIAGNOSTIC] Task type: {task.get('type')}, Hook eligible: {task.get('hook_eligible')}")
        
        # Check all possible message locations for maximum compatibility
        message = task.get('message', '')  # Check top level first
        if not message:
            # If not at top level, check in data field
            message = task.get('data', {}).get('message', '')
        logger.debug(f"[DIAGNOSTIC] Extracted message: {message[:100] if message else 'Empty'}...")
        
        if not message:
            logger.error(f"Task has no message field. Task structure: {task}")
            logger.error(f"[DIAGNOSTIC] Checked locations: task['message'] and task['data']['message']")
            return None
        
        logger.info(f"[DIAGNOSTIC] Successfully extracted message (length: {len(message)})")
        
        # Append full task details in markdown format
        message += "\n\n---\nFull details of message:\n```json\n"
        message += json.dumps(task, indent=2)
        message += "\n```\n"
        
        # Build resume command
        resume_cmd = self.build_resume_command(session_id, message)
        # Log FULL command for debugging
        logger.info(f"🔍 [DEBUG] Full resume command: {' '.join(resume_cmd)}")
        
        # Check and trim JSONL if needed (before execution)
        if session_id:
            logger.info(f"🔍 Checking JSONL size for session {session_id} before resume")
            try:
                # Use ClaudeExecutor's character-based trimming with config thresholds
                executor = ClaudeExecutor(
                    enable_compaction=True,
                    compaction_threshold=self.config.compact_threshold,
                    max_value_length=self.config.compact_max_value,
                    preserve_lines=self.config.compact_preserve_lines
                )
                executor._check_and_trim_if_needed(session_id)
            except Exception as e:
                logger.warning(f"JSONL trimming failed: {e}")
                # Continue anyway - don't block execution
        
        # Execute with session capture
        session_capture = SessionCapture()
        
        try:
            # Set up environment with CLAUDE_AGENT_TYPE for hook filtering
            env = os.environ.copy()
            env['CLAUDE_AGENT_TYPE'] = self.agent_type
            
            # Log the command being executed
            logger.info("🚀 Attempting claude command:")
            logger.info(f"   Command: {' '.join(resume_cmd)}")
            logger.info(f"   Session: {session_id}")
            logger.info(f"   Agent: {self.agent_type}")
            
            process = subprocess.Popen(
                resume_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=self.config.workspace if self.config.workspace else None,
                env=env  # Pass environment with agent type
            )
            
            # Process output and append to JSONL file
            if self.jsonl_path:
                with open(self.jsonl_path, 'a') as jsonl_file:
                    for line in iter(process.stdout.readline, ''):
                        if line:
                            session_capture.process_line(line)
                            jsonl_file.write(line)
                            jsonl_file.flush()
            else:
                # Process output without writing to file
                for line in iter(process.stdout.readline, ''):
                    if line:
                        session_capture.process_line(line)
            
            # Wait for process to complete
            process.wait()
            
            # Get new session ID
            new_session_id = session_capture.get_session_id()
            if new_session_id:
                logger.info(f"Resume completed with new session ID: {new_session_id}")
                return new_session_id
            else:
                logger.warning("Resume completed but no new session ID captured")
                return session_id  # Keep using old session ID
                
        except Exception as e:
            logger.error(f"Resume execution error: {e}")
            return None
    
    def run_with_polling(self, config_data: Dict[str, Any], workspace: str,
                        verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
        """
        Run agent with polling support.
        
        Args:
            config_data: Agent configuration data
            workspace: Workspace directory path
            verbose: Enable verbose output
            debug: Enable debug output
            
        Returns:
            Result dictionary with final status
        """
        # Set JSON enforcement flag from config
        self.enforce_json = config_data.get('enforce_json', False)
        
        logger.info(f"Starting {self.agent_type} agent with polling support")
        self.start_time = time.time()
        
        # Update config with provided values
        self.config.workspace = workspace
        self.config.verbose = verbose
        self.config.debug = debug
        
        # Check if we're resuming with an existing session
        if self.session_id:
            logger.info(f"📌 Resuming {self.agent_type} agent with existing session: {self.session_id}")
            result = {'session_id': self.session_id, 'status': 'resumed'}
            # For resumed sessions, reuse existing JSONL file or create one if not set
            if not self.jsonl_path:
                # Create a new JSONL file if none exists (shouldn't happen in normal flow)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                self.jsonl_path = os.path.join(
                    workspace, 'communication',
                    f'{self.agent_type}_{timestamp}.jsonl'
                )
                os.makedirs(os.path.dirname(self.jsonl_path), exist_ok=True)
                logger.info(f"Created new JSONL file for resumed session: {self.jsonl_path}")
        else:
            # Run initial agent execution
            logger.info(f"🚀 Starting initial {self.agent_type} agent execution")
            result = self.run_initial_agent(config_data, workspace, verbose, debug)
            
            # Extract session ID from result
            self.session_id = result.get('session_id')
            if not self.session_id:
                logger.error(f"No session ID captured from initial {self.agent_type} run")
                return result
            
            # Check and trim JSONL after initial execution completes
            logger.info(f"🔍 Checking JSONL size for session {self.session_id} after initial run")
            try:
                # Use ClaudeExecutor's character-based trimming with config thresholds
                executor = ClaudeExecutor(
                    enable_compaction=True,
                    compaction_threshold=self.config.compact_threshold,
                    max_value_length=self.config.compact_max_value,
                    preserve_lines=self.config.compact_preserve_lines
                )
                executor._check_and_trim_if_needed(self.session_id)
            except Exception as e:
                logger.warning(f"JSONL trimming after initial run failed: {e}")
                # Continue anyway - don't block execution
        
        # Use the JSONL path from initial run if available, otherwise create new one
        if not self.jsonl_path:
            # This should not happen if run_initial_agent worked correctly
            # But we'll create a fallback just in case
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.jsonl_path = os.path.join(
                workspace, 'communication',
                f'{self.agent_type}_{timestamp}.jsonl'
            )
            logger.warning(f"Creating new JSONL file for polling: {self.jsonl_path}")
        else:
            logger.info(f"Continuing with existing JSONL file: {self.jsonl_path}")
        
        # Get queue name for this agent
        queue_name = self.config.get_queue_name(self.agent_type)
        
        # Wait for session ID to be properly captured if just started
        if result.get('status') != 'resumed':
            wait_time = 0
            max_wait = 10  # Maximum 10 seconds wait
            while not self.session_id and wait_time < max_wait:
                logger.debug(f"Waiting for session ID capture... ({wait_time}s)")
                time.sleep(1)
                wait_time += 1
            
            if not self.session_id:
                logger.warning(f"Session ID not captured after {max_wait}s wait")
            else:
                # Give agent time to finish initial work
                logger.info(f"⏳ Waiting 5s for initial {self.agent_type} task to complete...")
                time.sleep(5)
        
        # Start polling loop
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] ========== ENTERING POLLING MODE ==========")
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] Session ID: {self.session_id}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] Queue name: {queue_name}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] Redis connected: {self.redis is not None}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] Config: max_polls={self.config.max_polls}, interval={self.config.interval}s, timeout={self.config.session_timeout}s")
        logger.info(f"[{self.agent_type.upper()}-POLLING-START] Starting main polling loop...")
        
        while self.poll_count < self.config.max_polls:
            logger.info(f"\n[{self.agent_type.upper()}-POLL-{self.poll_count}] ========== POLL ITERATION {self.poll_count} ==========")
            elapsed = time.time() - self.start_time
            logger.info(f"[{self.agent_type.upper()}-POLL-{self.poll_count}] Elapsed: {elapsed:.1f}s, Polls: {self.poll_count}/{self.config.max_polls}")
            
            try:
                # Check for termination signal (includes cancellation check)
                logger.info(f"[{self.agent_type.upper()}-POLL-{self.poll_count}] Checking termination conditions...")
                if self.check_termination():
                    logger.info(f"[{self.agent_type.upper()}-POLL-{self.poll_count}] ⛔ TERMINATING: {self.termination_reason}")
                    logger.info(f"{self.agent_type} agent terminating: {self.termination_reason}")
                    break
                logger.info(f"[{self.agent_type.upper()}-POLL-{self.poll_count}] No termination - continuing...")
                
                # For PE agent, poll from both queues with enhanced logging
                task = None
                if self.agent_type == 'pe':
                    logger.info(f"[PE-POLL-{self.poll_count}] ===== PE AGENT QUEUE CHECK =====")
                    
                    # ALWAYS log queue status
                    try:
                        if self.redis:
                            pe_tasks_len = self.redis.llen('pe_agent:tasks')
                            logger.info(f"[PE-POLL-{self.poll_count}] Queue 'pe_agent:tasks' has {pe_tasks_len} tasks")
                            
                            # Show first few tasks without removing
                            if pe_tasks_len > 0:
                                logger.info(f"[PE-POLL-{self.poll_count}] Peeking at tasks in queue:")
                                for i in range(min(pe_tasks_len, 3)):
                                    task_data = self.redis.lindex('pe_agent:tasks', i)
                                    if task_data:
                                        if isinstance(task_data, bytes):
                                            task_data = task_data.decode('utf-8')
                                        task_preview = json.loads(task_data)
                                        logger.info(f"[PE-POLL-{self.poll_count}]   Task[{i}]: type={task_preview.get('type')}, id={task_preview.get('task_id')}")
                        else:
                            logger.error(f"[PE-POLL-{self.poll_count}] ❌ NO REDIS CONNECTION!")
                    except Exception as e:
                        logger.error(f"[PE-POLL-{self.poll_count}] Error checking queue: {e}")
                    
                    # Poll from PE queue only
                    logger.info(f"[PE-POLL-{self.poll_count}] Attempting to poll from: {queue_name}")
                    task = self.poll_redis_queue(queue_name)  # pe_agent:tasks only
                    if task:
                        logger.info(f"[PE-POLL-{self.poll_count}] ✅ GOT TASK: {task}")
                        logger.info(f"PE agent found task from {queue_name} queue: {task.get('type', 'unknown')}")
                    else:
                        logger.info(f"[PE-POLL-{self.poll_count}] No task retrieved")
                else:
                    # Other agents poll from their designated queue only
                    task = self.poll_redis_queue(queue_name)
                
                if task:
                    logger.info(f"{self.agent_type} agent found task: {task.get('type', 'unknown')}")
                
                if task:
                    # Log task metadata for debugging
                    if task.get('hook_eligible'):
                        logger.info(f"📌 Processing hook-eligible task with priority: {task.get('priority', 'normal')}")
                    
                    # Execute resume with current session
                    new_session_id = self.execute_resume(self.session_id, task)
                    
                    if new_session_id:
                        self.session_id = new_session_id
                        logger.debug(f"Updated session ID: {self.session_id}")
                    else:
                        logger.error("Failed to execute resume, continuing with current session")
                    
                    # Reset poll count after successful task execution
                    self.poll_count = 0
                else:
                    # No task, increment poll count
                    old_count = self.poll_count
                    self.poll_count += 1
                    logger.info(f"[{self.agent_type.upper()}-NO-TASK] No task found, incrementing poll count: {old_count} -> {self.poll_count}")
                    
                    # Log status ALWAYS
                    elapsed = time.time() - self.start_time
                    logger.info(
                        f"[{self.agent_type.upper()}-STATUS] {self.agent_type} agent polling... "
                        f"(poll #{self.poll_count}/{self.config.max_polls}, "
                        f"elapsed {elapsed:.1f}s/{self.config.session_timeout}s, no tasks)"
                    )
                    
                    # Check if we should continue
                    logger.info(f"[{self.agent_type.upper()}-CHECK] Will continue? poll_count({self.poll_count}) < max_polls({self.config.max_polls}) = {self.poll_count < self.config.max_polls}")
                    logger.info(f"[{self.agent_type.upper()}-CHECK] Will continue? elapsed({elapsed:.1f}s) < timeout({self.config.session_timeout}s) = {elapsed < self.config.session_timeout}")
                    
                    # Wait before next poll
                    logger.info(f"[{self.agent_type.upper()}-SLEEP] Sleeping for {self.config.interval}s...")
                    time.sleep(self.config.interval)
                    logger.info(f"[{self.agent_type.upper()}-SLEEP] Woke up, continuing...")
                    
            except KeyboardInterrupt:
                logger.info(f"{self.agent_type} agent interrupted by user")
                self.should_terminate = True
                self.termination_reason = "User interrupt"
                break
            except Exception as e:
                # Check if we should terminate before continuing
                if self.check_termination():
                    logger.info(f"{self.agent_type} agent terminating during error handling: {self.termination_reason}")
                    break
                logger.error(f"{self.agent_type} polling error: {e}", exc_info=True)
                time.sleep(self.config.interval)
        # Calculate final statistics
        elapsed = time.time() - self.start_time
        status = 'terminated' if self.should_terminate else 'completed'
        
        logger.info(f"\n[{self.agent_type.upper()}-POLLING-END] ========== POLLING LOOP EXITED ==========")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] Status: {status}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] Total elapsed: {elapsed:.1f}s")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] Total polls: {self.poll_count}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] should_terminate: {self.should_terminate}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] termination_reason: {self.termination_reason}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] session_id: {self.session_id}")
        logger.info(f"[{self.agent_type.upper()}-POLLING-END] =====================================")
        
        return {
            'status': status,
            'session_id': self.session_id,
            'poll_count': self.poll_count,
            'duration': elapsed
        }


class PEAgentPollingWrapper(PollingWrapper):
    """Polling wrapper for PE (Performance Engineering) agent."""
    
    def __init__(self, config: Optional[PollingConfig] = None):
        """
        Initialize PE agent polling wrapper.
        
        Args:
            config: Polling configuration (uses defaults if not provided)
        """
        super().__init__('pe', config or PollingConfig())
        self.json_enforcer = None  # Will be set if enforcement enabled
        self.jsonl_path = None     # Track JSONL file for validation
    
    def run_initial_agent(self, config_data: Dict[str, Any], workspace: str,
                         verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
        """
        Run the initial PE agent execution.
        
        Args:
            config_data: PE agent configuration data
            workspace: Workspace directory path
            verbose: Enable verbose output
            debug: Enable debug output
            
        Returns:
            Result dictionary with status and session_id
        """
        logger.info("Running initial PE agent execution")
        
        # Initialize JSON enforcer if enforcement requested
        if config_data.get('enforce_json', False):
            self.json_enforcer = JSONEnforcer(logger)
            logger.info("🔒 JSON enforcement enabled for PE agent")
        
        # Build Claude command for PE agent
        cmd = [
            "claude",
            "-p", config_data.get('prompt', 'Review and optimize the code'),
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        # Note: claude CLI doesn't have a --workspace flag
        # The workspace is set via cwd parameter in subprocess.Popen
        
        # Add any additional configuration from config_data
        if config_data.get('model'):
            cmd.extend(["--model", config_data['model']])
        
        # Log FULL command for debugging
        logger.info(f"🔍 [DEBUG] Full PE agent start command: {' '.join(cmd)}")
        
        # Execute and capture session ID
        session_capture = SessionCapture()
        
        try:
            # Set up JSONL file for initial run - use agent_id from config if available
            agent_id = config_data.get('agent', {}).get('agent_id')
            if agent_id:
                jsonl_path = os.path.join(workspace, 'communication', f'{agent_id}.jsonl')
            else:
                # Fallback to timestamp-based naming
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                jsonl_path = os.path.join(workspace, 'communication', f'pe_{timestamp}.jsonl')
            
            # Ensure communication directory exists
            os.makedirs(os.path.dirname(jsonl_path), exist_ok=True)
            
            # Set up environment with CLAUDE_AGENT_TYPE for hook filtering
            env = os.environ.copy()
            env['CLAUDE_AGENT_TYPE'] = 'pe'  # PE agent type
            if agent_id:
                env['CLAUDE_AGENT_ID'] = agent_id  # Set agent ID if available
            
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=workspace,  # Set working directory for claude
                env=env  # Pass environment with agent type
            )
            
            # Write output to JSONL file
            with open(jsonl_path, 'w') as jsonl_file:
                for line in iter(process.stdout.readline, ''):
                    if line:
                        session_capture.process_line(line)
                        jsonl_file.write(line)
                        jsonl_file.flush()
            
            process.wait()
            
            # Store JSONL path for later use
            self.jsonl_path = jsonl_path
            
            # CRITICAL FIX: Parse PE feedback immediately after PE execution
            # Check for PE feedback file and create Redis tasks for hook injection
            session_id = session_capture.get_session_id()
            if session_id:
                # Look for PE feedback file
                feedback_file = Path(workspace) / 'communication' / f'pe_feedback_{session_id}.json'
                if feedback_file.exists():
                    logger.info(f"📄 Found PE feedback file: {feedback_file}")
                    try:
                        with open(feedback_file, 'r') as f:
                            pe_feedback = json.load(f)
                        
                        if pe_feedback:
                            feedback_type = pe_feedback.get('feedback_type')
                            message = pe_feedback.get('message')
                            category = pe_feedback.get('category', 'general')
                            priority = pe_feedback.get('priority', 'normal')
                            
                            logger.info(f"📊 PE feedback type: {feedback_type}")
                            logger.info(f"📈 Category: {category}, Priority: {priority}")
                            
                            # Create hook-eligible task for feedback
                            if feedback_type and message and self.redis_client:
                                task_id = f"pe_feedback_{session_id}_{int(time.time()*1000)}"
                                
                                # Create the complete task structure
                                complete_task = {
                                    "id": task_id,
                                    "type": "pe_feedback",
                                    "hook_eligible": True,
                                    "data": {
                                        "message": message,
                                        "category": category,
                                        "feedback_type": feedback_type,
                                        "priority": priority
                                    },
                                    "priority": priority,
                                    "timestamp": datetime.now().isoformat(),
                                    "session_id": session_id
                                }
                                
                                # Push to Redis queue
                                try:
                                    task_json = json.dumps(complete_task)
                                    self.redis_client.lpush("coder_agent:tasks", task_json)
                                    logger.info(f"✅ Pushed hook-eligible PE feedback task to Redis: {task_id}")
                                except Exception as e:
                                    logger.error(f"❌ Failed to push task to Redis: {e}")
                    
                    except Exception as e:
                        logger.error(f"❌ Failed to load PE feedback file: {e}")
                else:
                    logger.debug(f"No PE feedback file found at: {feedback_file}")
            
            # Apply JSON enforcement if enabled
            result = {
                'status': 'success',
                'session_id': session_id,
                'jsonl_path': jsonl_path
            }
            
            if self.json_enforcer:
                # Extract final result from JSONL for validation
                final_result = self._extract_final_result_from_jsonl(jsonl_path)
                if final_result:
                    # Validate with JSON enforcer
                    validated_result = self.json_enforcer.extract_json(final_result)
                    if validated_result:
                        # Validate against PE schema
                        is_valid, errors = PE_SCHEMA.validate(validated_result)
                        if not is_valid:
                            logger.warning(f"🔍 Initial PE output validation errors: {errors}")
                        else:
                            logger.info("✅ Initial PE output passed JSON validation")
                    else:
                        logger.warning("⚠️ Initial PE output failed JSON extraction")
                else:
                    logger.debug("No result found in JSONL for PE validation")
            
            return result
            
        except Exception as e:
            logger.error(f"PE agent initial execution error: {e}")
            return {'status': 'error', 'error': str(e)}
    
    def execute_resume(self, session_id: str, task: str) -> Optional[str]:
        """
        Execute Claude resume command with JSON validation for PE agent.
        
        Args:
            session_id: Current session ID
            task: Task to execute
            
        Returns:
            New session ID or None if execution fails
        """
        # Call parent method to handle the actual resume execution
        new_session_id = super().execute_resume(session_id, task)
        
        # If JSON enforcement is enabled and we have a new session, validate the output
        if self.json_enforcer and new_session_id and self.jsonl_path:
            # Extract the latest result for validation
            final_result = self._extract_final_result_from_jsonl(self.jsonl_path)
            if final_result:
                logger.info("🔍 Validating PE resume output...")
                validated_result = self.json_enforcer.extract_json(final_result)
                if validated_result:
                    # Validate against PE schema
                    is_valid, errors = PE_SCHEMA.validate(validated_result)
                    if not is_valid:
                        logger.warning(f"⚠️  PE resume output validation errors: {errors}")
                    else:
                        logger.info("✅ PE resume output passed JSON validation")
                else:
                    logger.warning("⚠️  PE resume output failed JSON extraction")
            else:
                logger.debug("No result found in JSONL for resume validation")
        
        return new_session_id


class CoderAgentPollingWrapper(PollingWrapper):
    """Polling wrapper for Coder agent."""
    
    def __init__(self, config: Optional[PollingConfig] = None):
        """
        Initialize Coder agent polling wrapper.
        
        Args:
            config: Polling configuration (uses defaults if not provided)
        """
        super().__init__('coder', config or PollingConfig())
        self.json_enforcer = None  # Will be initialized when enforce_json=True
    
    def run_initial_agent(self, config_data: Dict[str, Any], workspace: str,
                         verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
        """
        Run the initial Coder agent execution.
        
        Args:
            config_data: Coder agent configuration data
            workspace: Workspace directory path
            verbose: Enable verbose output
            debug: Enable debug output
            
        Returns:
            Result dictionary with status and session_id
        """
        logger.info("Running initial Coder agent execution")
        
        # Initialize JSON enforcer if enforcement requested
        if config_data.get('enforce_json', False):
            self.json_enforcer = JSONEnforcer(logger)
            logger.info("🔒 JSON enforcement enabled for Coder agent")
        
        # Build Claude command for Coder agent
        cmd = [
            "claude",
            "-p", config_data.get('prompt', 'Implement the requested functionality'),
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        # Note: claude CLI doesn't have a --workspace flag
        # The workspace is set via cwd parameter in subprocess.Popen
        
        # Add any additional configuration from config_data
        if config_data.get('model'):
            cmd.extend(["--model", config_data['model']])
        
        
        # Add hooks if specified
        if config_data.get('hooks'):
            for hook in config_data['hooks']:
                cmd.extend(["--hook", hook])
        
        # Log FULL command for debugging
        logger.info(f"🔍 [DEBUG] Full Coder agent start command: {' '.join(cmd)}")
        
        # Execute and capture session ID
        session_capture = SessionCapture()
        
        try:
            # Set up JSONL file for initial run - use agent_id from config if available
            agent_id = config_data.get('agent', {}).get('agent_id')
            if agent_id:
                jsonl_path = os.path.join(workspace, 'communication', f'{agent_id}.jsonl')
            else:
                # Fallback to timestamp-based naming
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                jsonl_path = os.path.join(workspace, 'communication', f'coder_{timestamp}.jsonl')
            
            # Ensure communication directory exists
            os.makedirs(os.path.dirname(jsonl_path), exist_ok=True)
            
            # Set up environment with CLAUDE_AGENT_TYPE for hook filtering
            env = os.environ.copy()
            env['CLAUDE_AGENT_TYPE'] = 'coder'  # Coder agent type
            if agent_id:
                env['CLAUDE_AGENT_ID'] = agent_id  # Set agent ID if available
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                cwd=workspace,  # Set working directory for claude
                env=env  # Pass environment with agent type
            )
            
            # Write output to JSONL file
            with open(jsonl_path, 'w') as jsonl_file:
                for line in iter(process.stdout.readline, ''):
                    if line:
                        session_capture.process_line(line)
                        jsonl_file.write(line)
                        jsonl_file.flush()
            
            process.wait()
            
            # Store JSONL path for later use
            self.jsonl_path = jsonl_path
            
            # Apply JSON enforcement if enabled
            result = {
                'status': 'success',
                'session_id': session_capture.get_session_id(),
                'jsonl_path': jsonl_path
            }
            
            if self.json_enforcer:
                # Extract final result from JSONL for validation
                final_result = self._extract_final_result_from_jsonl(jsonl_path)
                if final_result:
                    # Validate with JSON enforcer
                    validated_result = self.json_enforcer.extract_json(final_result)
                    if validated_result:
                        # Validate against Coder schema
                        is_valid, errors = CODER_SCHEMA.validate(validated_result)
                        if not is_valid:
                            logger.warning(f"🔍 Initial Coder output validation errors: {errors}")
                        else:
                            logger.info("✅ Initial Coder output passed JSON validation")
                        result['validated_json'] = validated_result
                        result['validation_errors'] = errors
                    else:
                        logger.warning("⚠️  Initial Coder output failed JSON extraction")
                        result['validation_errors'] = ["Failed to extract valid JSON"]
                else:
                    logger.warning("⚠️  No result found in JSONL for validation")
            
            return result
            
        except Exception as e:
            logger.error(f"Coder agent initial execution error: {e}")
            return {'status': 'error', 'error': str(e)}
    
    def _extract_final_result_from_jsonl(self, jsonl_path: str) -> Optional[str]:
        """
        Extract the final result content from JSONL file for validation.
        Uses multiple extraction strategies for robustness.
        
        Args:
            jsonl_path: Path to the JSONL file
            
        Returns:
            Final result text or None if not found
        """
        try:
            with open(jsonl_path, 'r') as f:
                lines = f.readlines()
            
            # Strategy 1: Look for the last 'result' type entry
            for line in reversed(lines):
                try:
                    data = json.loads(line.strip())
                    if data.get('type') == 'result':
                        # Multiple content field strategies
                        result_text = None
                        if 'content' in data:
                            # Handle both string and structured content
                            content = data['content']
                            if isinstance(content, str):
                                result_text = content
                            elif isinstance(content, list) and content:
                                # Extract text from content blocks
                                for block in content:
                                    if isinstance(block, dict) and block.get('type') == 'text':
                                        result_text = block.get('text', '')
                                        break
                        elif 'message' in data:
                            result_text = data['message']
                        elif 'text' in data:
                            result_text = data['text']
                        
                        if result_text:
                            return result_text
                            
                except json.JSONDecodeError:
                    continue
            
            # Strategy 2: Look for assistant messages
            for line in reversed(lines):
                try:
                    data = json.loads(line.strip())
                    if data.get('type') == 'assistant':
                        message = data.get('message', {})
                        if 'content' in message:
                            content = message['content']
                            if isinstance(content, list) and content:
                                for block in content:
                                    if isinstance(block, dict) and block.get('type') == 'text':
                                        text = block.get('text', '')
                                        if text:
                                            return text
                except json.JSONDecodeError:
                    continue
            
            # Strategy 3: Last resort - any line with JSON-like content
            for line in reversed(lines):
                line = line.strip()
                if line and (line.startswith('{') or line.startswith('```json')):
                    return line
            
            return None
            
        except Exception as e:
            logger.warning(f"Error extracting result from JSONL: {e}")
            return None
    
    def execute_resume(self, session_id: str, task: Dict[str, Any]) -> Optional[str]:
        """
        Execute Claude resume command with JSON validation for Coder agent.
        
        Args:
            session_id: Current session ID
            task: Task to execute
            
        Returns:
            New session ID or None if execution fails
        """
        # Call parent method to handle the actual resume execution
        new_session_id = super().execute_resume(session_id, task)
        
        # If JSON enforcement is enabled and we have a new session, validate the output
        if self.json_enforcer and new_session_id and self.jsonl_path:
            # Extract the latest result for validation
            final_result = self._extract_final_result_from_jsonl(self.jsonl_path)
            if final_result:
                logger.info("🔍 Validating Coder resume output...")
                validated_result = self.json_enforcer.extract_json(final_result)
                if validated_result:
                    # Validate against Coder schema
                    is_valid, errors = CODER_SCHEMA.validate(validated_result)
                    if not is_valid:
                        logger.warning(f"⚠️  Coder resume output validation errors: {errors}")
                    else:
                        logger.info("✅ Coder resume output passed JSON validation")
                else:
                    logger.warning("⚠️  Coder resume output failed JSON extraction")
            else:
                logger.debug("No result found in JSONL for resume validation")
        
        return new_session_id


# Convenience functions for direct usage
def run_pe_agent_with_polling(config_data: Dict[str, Any], workspace: str,
                              polling_config: Optional[PollingConfig] = None,
                              verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
    """
    Run PE agent with polling support.
    
    Args:
        config_data: PE agent configuration
        workspace: Workspace directory
        polling_config: Polling configuration (uses defaults if not provided)
        verbose: Enable verbose output
        debug: Enable debug output
        
    Returns:
        Result dictionary with final status
    """
    wrapper = PEAgentPollingWrapper(polling_config)
    return wrapper.run_with_polling(config_data, workspace, verbose, debug)


def run_coder_agent_with_polling(config_data: Dict[str, Any], workspace: str,
                                 polling_config: Optional[PollingConfig] = None,
                                 verbose: bool = False, debug: bool = False) -> Dict[str, Any]:
    """
    Run Coder agent with polling support.
    
    Args:
        config_data: Coder agent configuration
        workspace: Workspace directory
        polling_config: Polling configuration (uses defaults if not provided)
        verbose: Enable verbose output
        debug: Enable debug output
        
    Returns:
        Result dictionary with final status
    """
    wrapper = CoderAgentPollingWrapper(polling_config)
    return wrapper.run_with_polling(config_data, workspace, verbose, debug)