"""
Coder Monitor Implementation
Monitors Coder agent output for feedback requests and creates Redis tasks for PE agent.
Includes termination signal checking for graceful shutdown.
"""

import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
import os

logger = logging.getLogger(__name__)


class CoderMonitor:
    """Monitor Coder agent output for feedback requests and manage PE session chain."""
    
    def __init__(self, orchestrator):
        """
        Initialize the Coder Monitor.
        
        Args:
            orchestrator: The orchestrator instance with configs and Redis client
        """
        self.orchestrator = orchestrator
        self.pe_session_chain = []  # Track all PE sessions
        self.current_pe_session = None  # Current PE session for resume
        self.should_terminate = False  # Termination flag
        self.processed_lines = {}  # Track processed lines per file
        self.termination_pubsub = None  # Redis pub/sub for termination
        
        # Result tracking for accountability
        self.results_seen = set()  # Track all results we've seen
        self.results_processed = {}  # Result ID -> processing status
        self.results_with_errors = {}  # Result ID -> error message
        self.task_creation_map = {}  # Result ID -> task ID
        self.check_count = 0  # Total number of checks performed
        
        # Setup dedicated logger for coder monitor
        self.coder_logger = self._setup_dedicated_logger()
        
        # Note: Termination monitoring is handled by the orchestrator's termination controller
    
    def _setup_dedicated_logger(self):
        """Setup dedicated logger with file handler for coder monitor."""
        coder_logger = logging.getLogger('coder_monitor')
        coder_logger.setLevel(logging.INFO)
        
        # Create log file in workspace if available, otherwise in current directory
        log_dir = self.orchestrator.workspace if hasattr(self.orchestrator, 'workspace') else Path('.')
        log_file = log_dir / 'coder_monitor.log'
        
        # Create rotating file handler (10MB max, keep 5 backups)
        handler = RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        
        # Set formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S.%f'[:-3]  # Include milliseconds
        )
        handler.setFormatter(formatter)
        
        # Clear any existing handlers to avoid duplicates
        coder_logger.handlers.clear()
        coder_logger.addHandler(handler)
        
        # Also log to console at INFO level
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        coder_logger.addHandler(console_handler)
        
        coder_logger.info("[INIT] Coder monitor logger initialized")
        coder_logger.info(f"[INIT] Log file: {log_file}")
        
        return coder_logger
        
    async def _monitor_loop(self, session_id: str, enable_stage2: bool = False) -> None:
        """
        Internal monitoring loop that can be retried on failure.
        
        Args:
            session_id: Coder session ID for this run
            enable_stage2: (Deprecated) Stage 2 is now always enabled for coder monitor
        """
        # Get agent_id from config (fallback to coder_{session_id})
        coder_agent_id = self.orchestrator.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
        
        # ALWAYS enable stage 2 for coder monitor - we need Redis task creation
        enable_stage2 = True
        logger.info(f"[CODER-MONITOR] Starting with Stage 2 ENABLED (Redis task creation active)")
        
        stage = "CODER-STAGE2"  # Always Stage 2
        logger.info(f"[{stage}-MONITOR] Starting Coder output monitor for agent {coder_agent_id}")
        logger.info(f"[{stage}-MONITOR] Will create Redis tasks for PE review when feedback is requested")
        
        check_count = 0
        feedback_requests = 0
        
        # Start PE response monitor in parallel if Stage 2
        pe_monitor_task = None
        if enable_stage2:
            pe_monitor_task = asyncio.create_task(
                self.monitor_pe_responses(session_id)
            )
            logger.info(f"[{stage}-MONITOR] Started PE response monitor for session tracking")
        
        # Wait for Coder to start
        logger.info(f"[{stage}-MONITOR] Waiting 10 seconds for Coder to start...")
        await asyncio.sleep(10)
        
        try:
            # Note: Termination monitoring is handled by the orchestrator's termination controller
            # The should_terminate flag can be set externally by the orchestrator
            
            while not self.should_terminate:
                check_count += 1
                self.check_count = check_count
                
                # Heartbeat logging
                self.coder_logger.info(f"[HEARTBEAT] Check #{check_count} at {datetime.now().isoformat()}")
                self.coder_logger.info(f"[HEARTBEAT] Monitor alive - Results seen: {len(self.results_seen)}, Tasks created: {feedback_requests}")
                
                # Monitor coder JSONL file using agent_id
                coder_jsonl = self.orchestrator.comm_dir / f"{coder_agent_id}.jsonl"
                self.coder_logger.info(f"[WAKE] Monitoring file: {coder_jsonl}")
                
                if coder_jsonl.exists():
                    # Get file stats
                    file_size = os.path.getsize(coder_jsonl)
                    self.coder_logger.info(f"[FILE] Size: {file_size} bytes")
                    
                    # Get last processed line from Redis for crash recovery
                    current_line = self.get_last_processed_line(str(coder_jsonl))
                    
                    # ALWAYS read file to check for new lines (FIX for the bug)
                    with open(coder_jsonl, 'r') as f:
                        lines = f.readlines()
                        total_lines = len(lines)
                    
                    self.coder_logger.info(f"[FILE] Total lines: {total_lines}, Last processed: {current_line}")
                    self.coder_logger.info(f"[FILE] New lines to process: {max(0, total_lines - current_line)}")
                    
                    # Process new lines if any
                    if current_line < total_lines:
                        self.coder_logger.info(f"[PROCESSING] Found {total_lines - current_line} new lines")
                        
                        # Process only new lines since last check
                        for i in range(current_line, total_lines):
                            line = lines[i]
                            self.coder_logger.info(f"[LINE] Processing line {i+1}/{total_lines}")
                            self.coder_logger.info(f"[LINE] Content preview: {line[:100]}...")
                            
                            try:
                                event = json.loads(line.strip())
                                self.coder_logger.info(f"[LINE] Event type: '{event.get('type', 'NONE')}', session: {event.get('session_id', 'NONE')[:8]}...")
                                
                                # Check for feedback request in result messages
                                self.coder_logger.info(f"[VALIDATE] Checking line {i+1}: type='{event.get('type')}'")
                                
                                if event.get('type') == 'result':
                                    self.coder_logger.info(f"[VALIDATE] Result type confirmed, checking 'result' field")
                                    # Generate result ID for tracking
                                    result_id = f"{event.get('session_id', 'unknown')}_{i+1}"
                                    
                                    # Check if we've seen this result before
                                    if result_id in self.results_seen:
                                        self.coder_logger.info(f"[DUPLICATE] Skipping already-seen result: {result_id}")
                                        continue
                                    
                                    self.results_seen.add(result_id)
                                    self.coder_logger.info(f"[NEW-RESULT] Found result at line {i+1}, ID: {result_id}")
                                    self.coder_logger.info(f"[RESULT] Session ID: {event.get('session_id', 'NONE')[:8]}...")
                                    
                                    if not event.get('result'):
                                        self.coder_logger.warning(f"[VALIDATE] Result field is empty or missing for result ID: {result_id}")
                                        self.results_with_errors[result_id] = "Empty result field"
                                        continue
                                    
                                    # Parse inner JSON (result is a stringified JSON)
                                    try:
                                        self.coder_logger.info(f"[VALIDATE] Attempting to parse result JSON for ID: {result_id}")
                                        result_data = json.loads(event['result'])
                                        self.coder_logger.info(f"[VALIDATE] Result JSON parsed successfully")
                                        self.coder_logger.info(f"[VALIDATE] Fields present: {list(result_data.keys())}")
                                        self.coder_logger.info(f"[RESULT] Feedback requested: {result_data.get('feedback_requested')}")
                                        self.coder_logger.info(f"[RESULT] Task complete: {result_data.get('task_complete')}")
                                        self.coder_logger.info(f"[RESULT] Feedback incorporated: {result_data.get('feedback_incorporated')}")
                                    except (json.JSONDecodeError, TypeError) as e:
                                        self.coder_logger.error(f"[VALIDATE] JSON decode error for result {result_id}: {e}")
                                        self.coder_logger.error(f"[VALIDATE] Raw content: {event['result'][:200]}...")
                                        self.results_with_errors[result_id] = f"JSON decode error: {str(e)}"
                                        continue
                                    
                                    # Log validation details
                                    self.coder_logger.info(f"[VALIDATE] feedback_requested={result_data.get('feedback_requested')}")
                                    self.coder_logger.info(f"[VALIDATE] task_complete={result_data.get('task_complete')}")
                                    self.coder_logger.info(f"[VALIDATE] feedback_incorporated={result_data.get('feedback_incorporated')}")
                                    
                                    if result_data.get('feedback_requested') == True:
                                        feedback_requests += 1
                                        logger.info(f"[{stage}-MONITOR] 🔍 Found feedback request #{feedback_requests}")
                                        logger.info(f"[{stage}-MONITOR] Task complete: {result_data.get('task_complete')}")
                                        logger.info(f"[{stage}-MONITOR] Message preview: {result_data.get('message', '')[:100]}...")
                                        
                                        self.coder_logger.info(f"[FEEDBACK] ✅ Feedback requested - will create PE task")
                                        self.coder_logger.info(f"[FEEDBACK] This is feedback request #{feedback_requests}")
                                        self.coder_logger.info(f"[FEEDBACK] Task complete: {result_data.get('task_complete')}")
                                        self.coder_logger.info(f"[FEEDBACK] Message: {result_data.get('message', '')[:200]}...")
                                        self.coder_logger.info(f"[FEEDBACK] Work artifacts: {result_data.get('work_artifacts', [])}")
                                        
                                        # CRITICAL: Set CODER_TASK_COMPLETE when task is complete
                                        if result_data.get('task_complete') == True:
                                            logger.info(f"[{stage}-MONITOR] 🎯 CODER TASK COMPLETE detected - setting Redis signal")
                                            self.orchestrator.redis_client.set('CODER_TASK_COMPLETE', 'true')
                                            logger.info(f"[{stage}-MONITOR] ✅ Set CODER_TASK_COMPLETE=true in Redis")
                                            
                                            # Update termination controller if available
                                            if hasattr(self.orchestrator, 'termination_controller') and self.orchestrator.termination_controller:
                                                self.orchestrator.termination_controller.update_coder_state(
                                                    task_complete=True,
                                                    response=result_data
                                                )
                                                logger.info(f"[{stage}-MONITOR] ✅ Updated termination controller with Coder task completion")
                                        
                                        # Always create PE review task (Stage 2 is always enabled)
                                        logger.info(f"[{stage}-MONITOR] Creating PE review task for feedback request #{feedback_requests}")
                                        
                                        # Create task for PE with proper session management
                                        self.coder_logger.info(f"[TASK] Creating PE review task for result {result_id}")
                                        task_created = self.create_pe_review_task(
                                            session_id,
                                            result_data,
                                            event.get('session_id'),  # Coder's session
                                            feedback_requests
                                        )
                                        
                                        if task_created:
                                            logger.info(f"[{stage}-MONITOR] ✅ Created PE review task #{feedback_requests}")
                                            self.coder_logger.info(f"[TASK] ✅ Successfully created PE review task #{feedback_requests}")
                                            self.results_processed[result_id] = f"task_created_{feedback_requests}"
                                            
                                            # Track task creation
                                            task_id = f"coder_review_{session_id}_{feedback_requests}"
                                            self.task_creation_map[result_id] = task_id
                                        else:
                                            logger.error(f"[{stage}-MONITOR] ❌ Failed to create PE review task")
                                            self.coder_logger.error(f"[TASK] ❌ Failed to create PE review task for result {result_id}")
                                            self.results_with_errors[result_id] = "Task creation failed"
                                    else:
                                        # Result doesn't request feedback
                                        self.coder_logger.info(f"[FEEDBACK] No feedback requested for result {result_id}")
                                        self.coder_logger.info(f"[FEEDBACK] Skipping - feedback_requested={result_data.get('feedback_requested')}")
                                        self.results_processed[result_id] = "no_feedback_requested"
                                        
                            except json.JSONDecodeError as e:
                                self.coder_logger.error(f"[LINE] JSON decode error at line {i+1}: {e}")
                                self.coder_logger.error(f"[LINE] Content: {line[:100]}...")
                                logger.debug(f"[{stage}-MONITOR] Skipping non-JSON line: {e}")
                            except Exception as e:
                                self.coder_logger.error(f"[LINE] Unexpected error processing line {i+1}: {e}")
                                self.coder_logger.error(f"[LINE] Exception type: {type(e).__name__}")
                                logger.debug(f"[{stage}-MONITOR] Error processing line: {e}")
                        
                        # Always update to the last line we've seen
                        if total_lines > current_line:
                            self.set_last_processed_line(str(coder_jsonl), total_lines)
                    else:
                        # No new lines
                        self.coder_logger.info(f"[WAITING] No new lines, sleeping...")
                else:
                    # File doesn't exist yet
                    self.coder_logger.info(f"[WAITING] JSONL file does not exist yet: {coder_jsonl}")
                
                # Periodic status update
                if check_count % 6 == 0:
                    logger.info(f"[{stage}-MONITOR] Status - Checks: {check_count}, Feedback requests: {feedback_requests}")
                    
                # Summary every 10 checks
                if check_count % 10 == 0:
                    self.coder_logger.info(f"[SUMMARY] Checks: {check_count}, Results seen: {len(self.results_seen)}, Tasks created: {feedback_requests}")
                    self.coder_logger.info(f"[SUMMARY] Errors: {len(self.results_with_errors)}, Last line: {current_line if 'current_line' in locals() else 0}")
                
                # Check every 10 seconds
                await asyncio.sleep(10)
                
        except asyncio.CancelledError:
            logger.info(f"[{stage}-MONITOR] Monitor cancelled")
        finally:
            # Clean up PE monitor task if it exists
            if pe_monitor_task:
                pe_monitor_task.cancel()
                try:
                    await pe_monitor_task
                except asyncio.CancelledError:
                    pass
                    
        logger.info(f"[{stage}-MONITOR] Monitor stopped - Processed {feedback_requests} feedback requests")
        
        # Log final summary
        self.log_final_summary(feedback_requests)
    
    async def monitor_pe_responses(self, session_id: str) -> None:
        """
        Monitor PE responses to:
        1. Update PE session chain for future resumes
        2. Detect termination signals (feedback_type: "approved")
        
        Args:
            session_id: The main session ID for this run
        """
        # Get PE agent_id from config
        pe_agent_id = self.orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
        logger.info(f"[PE-RESPONSE-MONITOR] Starting PE response monitor for agent {pe_agent_id}")

        pe_jsonl = self.orchestrator.comm_dir / f"{pe_agent_id}.jsonl"
        last_line = 0
        
        try:
            while not self.should_terminate:
                if pe_jsonl.exists():
                    with open(pe_jsonl, 'r') as f:
                        lines = f.readlines()
                        
                        for line_num, line in enumerate(lines[last_line:], start=last_line):
                            try:
                                event = json.loads(line.strip())
                                
                                # Capture PE's new session ID for resume chain
                                if event.get('type') == 'result' and event.get('session_id'):
                                    old_session = self.current_pe_session
                                    self.current_pe_session = event['session_id']
                                    self.pe_session_chain.append(event['session_id'])
                                    
                                    if old_session:
                                        logger.info(f"[PE-SESSION] Updated: {old_session[:8]}... → {self.current_pe_session[:8]}...")
                                    else:
                                        logger.info(f"[PE-SESSION] Initial session: {self.current_pe_session[:8]}...")
                                
                                # Check for termination signal
                                if event.get('type') == 'result' and event.get('result'):
                                    try:
                                        result_data = json.loads(event['result'])
                                        feedback_type = result_data.get('feedback_type')
                                        
                                        if feedback_type == 'approved':
                                            logger.info("✅ [TERMINATION] PE approved - workflow complete")
                                            logger.info(f"[TERMINATION] PE message: {result_data.get('message', '')[:100]}...")
                                            
                                            # CRITICAL: Update termination controller with PE approval
                                            if hasattr(self.orchestrator, 'termination_controller') and self.orchestrator.termination_controller:
                                                self.orchestrator.termination_controller.update_pe_state(
                                                    termination_signal=True,
                                                    feedback_type="approved",
                                                    response=result_data
                                                )
                                                logger.info("[TERMINATION] ✅ Updated termination controller with PE approval")
                                            
                                            # Also set Redis key directly for redundancy
                                            if self.orchestrator.redis_client:
                                                self.orchestrator.redis_client.client.set("PE_TERMINATION_SIGNAL", "true")
                                                self.orchestrator.redis_client.client.set("PE_FEEDBACK_TYPE", "approved")
                                                logger.info("[TERMINATION] ✅ Set PE_TERMINATION_SIGNAL=true in Redis")
                                            
                                            self.should_terminate = True
                                            break
                                        elif feedback_type:
                                            logger.info(f"[PE-FEEDBACK] Type: {feedback_type}")
                                            
                                    except (json.JSONDecodeError, TypeError):
                                        # Result might not be JSON
                                        pass
                                        
                            except Exception as e:
                                logger.debug(f"[PE-RESPONSE-MONITOR] Error processing line {line_num}: {e}")
                        
                        last_line = len(lines)
                
                # Check every 5 seconds
                await asyncio.sleep(5)
                
        except asyncio.CancelledError:
            logger.info("[PE-RESPONSE-MONITOR] Monitor cancelled")
            
        logger.info(f"[PE-RESPONSE-MONITOR] Monitor stopped - Tracked {len(self.pe_session_chain)} PE sessions")
    
    def create_pe_review_task(
        self,
        coder_session_id: str,
        coder_data: Dict[str, Any],
        coder_claude_session: str,
        task_number: int
    ) -> bool:
        """
        Create a Redis task for PE agent to review Coder's work.
        Uses PE's own session chain for context continuity.
        
        Args:
            coder_session_id: Our internal session ID
            coder_data: The parsed Coder response data
            coder_claude_session: Coder's Claude CLI session ID
            task_number: Sequential task number
            
        Returns:
            bool: True if task was created successfully
        """
        logger.info(f"[DEBUG-TASK-CREATE] ENTERING create_pe_review_task")
        logger.info(f"[DEBUG-TASK-CREATE] coder_session_id: {coder_session_id}")
        logger.info(f"[DEBUG-TASK-CREATE] task_number: {task_number}")
        logger.info(f"[DEBUG-TASK-CREATE] coder_data keys: {list(coder_data.keys())}")
        
        # Check for latest PE session from Redis (set by PE monitor)
        try:
            redis_pe_session = self.orchestrator.redis_client.client.get("pe_sessions:current")
            if redis_pe_session:
                self.current_pe_session = redis_pe_session
                logger.info(f"[CODER-MONITOR] Using PE session from Redis: {redis_pe_session[:8]}...")
        except Exception as e:
            logger.debug(f"[CODER-MONITOR] Could not get PE session from Redis: {e}")
        
        # Get JSON enforcement from PE config
        logger.info(f"[DEBUG-TASK-CREATE] Checking orchestrator for pe_config...")
        json_enforcement = ""
        if hasattr(self.orchestrator, 'pe_config'):
            logger.info(f"[DEBUG-TASK-CREATE] orchestrator has pe_config")
            if self.orchestrator.pe_config:
                logger.info(f"[DEBUG-TASK-CREATE] pe_config is not None")
                json_enforcement = self.orchestrator.pe_config.get('prompt', {}).get('json_enforcement', '')
                logger.info(f"[DEBUG-TASK-CREATE] json_enforcement length: {len(json_enforcement)}")
            else:
                logger.info(f"[DEBUG-TASK-CREATE] pe_config is None")
        else:
            logger.info(f"[DEBUG-TASK-CREATE] orchestrator has NO pe_config attribute")
        
        # Build comprehensive review prompt
        review_prompt = f"""
The Coder agent has requested feedback on their implementation.

**Coder's Status Report:**
- Task Complete: {coder_data.get('task_complete', False)}
- Feedback Incorporated: {coder_data.get('feedback_incorporated', False)}
- Feedback Requested: {coder_data.get('feedback_requested', False)}

**Coder's Message:**
{coder_data.get('message', '')}

**Work Artifacts Created:**
{', '.join(coder_data.get('work_artifacts', []))}
These files are available in: {self.orchestrator.workspace}

**YOUR REVIEW OBJECTIVES:**
1. Check for bugs, logical flaws, and edge cases
2. Evaluate design patterns and code structure
3. Assess completeness and optimization
4. Verify task requirements are met

**CRITICAL DECISION LOGIC:**
- If task_complete=true AND implementation is bug-free, optimized, and complete:
  → Respond with feedback_type="approved" (this will terminate the workflow)
- If task_complete=true BUT issues found:
  → Respond with feedback_type="optimization" and detailed feedback
- If task_complete=false:
  → Respond with feedback_type="continue" or "optimization" (DO NOT send "approved")
  → Provide guidance for completion

{json_enforcement}
"""
        
        task = {
            "id": f"coder_review_{coder_session_id}_{task_number}",
            "type": "coder_review",
            "hook_eligible": True,  # CRITICAL: Enable hook injection for PE agent
            "priority": "high",  # Coder feedback is always high priority
            "message": review_prompt,
            "pe_session_id": self.current_pe_session,  # PE's session for resume (can be None for first task)
            "data": {
                "coder_session_id": coder_claude_session,
                "task_complete": coder_data.get('task_complete'),
                "feedback_incorporated": coder_data.get('feedback_incorporated'),
                "work_artifacts": coder_data.get('work_artifacts', []),
                "workspace": str(self.orchestrator.workspace)
            },
            "timestamp": datetime.now().isoformat()
        }
        
        # Log task creation details
        self.coder_logger.info(f"[TASK] Creating task ID: {task['id']}")
        self.coder_logger.info(f"[TASK] Queue: pe_agent:tasks, Priority: {task['priority']}")
        self.coder_logger.info(f"[TASK] Hook eligible: {task['hook_eligible']}")
        
        # Add to PE's polling queue (confirmed from test_pe_polling_real.py)
        queue_name = 'pe_agent:tasks'
        
        try:
            redis_client = self.orchestrator.redis_client
            
            # Get queue length before - use redis_client.client to access the actual Redis client
            logger.info(f"[DEBUG-TASK-CREATE] Getting queue length before...")
            queue_length_before = redis_client.client.llen(queue_name)
            logger.info(f"[DEBUG-TASK-CREATE] Queue length before: {queue_length_before}")
            
            # Push task to queue - use redis_client.client to access the actual Redis client
            task_json = json.dumps(task)
            logger.info(f"[DEBUG-TASK-CREATE] Pushing task to Redis...")
            redis_client.client.rpush(queue_name, task_json)
            logger.info(f"[DEBUG-TASK-CREATE] ✓ Task pushed to Redis")
            
            # Get queue length after - use redis_client.client to access the actual Redis client
            queue_length_after = redis_client.client.llen(queue_name)
            logger.info(f"[DEBUG-TASK-CREATE] Queue length after: {queue_length_after}")
            
            logger.info(f"📊 [REDIS] Queue '{queue_name}': {queue_length_before} → {queue_length_after}")
            logger.info(f"📝 [REDIS] Task ID: {task['id']}")
            logger.info(f"📝 [REDIS] PE session for resume: {self.current_pe_session[:8] if self.current_pe_session else 'None (initial)'}")
            
            # Store task metadata for tracking - use redis_client.client to access the actual Redis client
            redis_client.client.hset(f"task:{task['id']}", mapping={
                "status": "queued",
                "created_at": task['timestamp'],
                "coder_session": coder_claude_session,
                "pe_session": self.current_pe_session or "initial",
                "task_complete": str(coder_data.get('task_complete', False))
            })
            
            logger.info(f"[DEBUG-TASK-CREATE] ✅ SUCCESSFULLY created task and returning True")
            self.coder_logger.info(f"[TASK] ✅ Successfully created and queued task {task['id']}")
            return True
            
        except Exception as e:
            logger.error(f"[DEBUG-TASK-CREATE] ❌ EXCEPTION in create_pe_review_task: {e}")
            import traceback
            logger.error(f"[DEBUG-TASK-CREATE] Traceback:\n{traceback.format_exc()}")
            return False
    
    def get_last_processed_line(self, file_path: str) -> int:
        """
        Get last processed line from Redis for crash recovery.
        
        Args:
            file_path: Path to the file being monitored
            
        Returns:
            int: Last processed line number (0 if not found)
        """
        try:
            key = f"monitor:coder:last_line:{file_path}"
            value = self.orchestrator.redis_client.get(key)
            if value:
                return int(value)
        except Exception as e:
            logger.debug(f"Error getting last processed line: {e}")
        return 0
    
    def set_last_processed_line(self, file_path: str, line_num: int):
        """
        Store last processed line in Redis for crash recovery.
        
        Args:
            file_path: Path to the file being monitored
            line_num: Line number to store
        """
        try:
            key = f"monitor:coder:last_line:{file_path}"
            self.orchestrator.redis_client.set(key, str(line_num))
        except Exception as e:
            logger.debug(f"Error setting last processed line: {e}")
    
    def log_final_summary(self, feedback_requests: int):
        """Log comprehensive summary when monitor stops."""
        self.coder_logger.info("[FINAL-SUMMARY] ========== Coder Monitor Summary ==========")
        self.coder_logger.info(f"[FINAL-SUMMARY] Total checks performed: {self.check_count}")
        self.coder_logger.info(f"[FINAL-SUMMARY] Results seen: {len(self.results_seen)}")
        self.coder_logger.info(f"[FINAL-SUMMARY] Results processed: {len(self.results_processed)}")
        self.coder_logger.info(f"[FINAL-SUMMARY] Results with errors: {len(self.results_with_errors)}")
        self.coder_logger.info(f"[FINAL-SUMMARY] Tasks created: {feedback_requests}")
        self.coder_logger.info(f"[FINAL-SUMMARY] PE sessions tracked: {len(self.pe_session_chain)}")
        
        # Log successful results
        if self.results_processed:
            self.coder_logger.info("[FINAL-SUMMARY] === Successfully Processed Results ===")
            for result_id, status in self.results_processed.items():
                self.coder_logger.info(f"[FINAL-SUMMARY]   {result_id}: {status}")
        
        # Log failed results
        if self.results_with_errors:
            self.coder_logger.info("[FINAL-SUMMARY] === Failed Results ===")
            for result_id, error in self.results_with_errors.items():
                self.coder_logger.info(f"[FINAL-SUMMARY]   {result_id}: {error}")
        
        # Log task creation mapping
        if self.task_creation_map:
            self.coder_logger.info("[FINAL-SUMMARY] === Task Creation Mapping ===")
            for result_id, task_id in self.task_creation_map.items():
                self.coder_logger.info(f"[FINAL-SUMMARY]   {result_id} -> {task_id}")
        
        self.coder_logger.info("[FINAL-SUMMARY] =========================================")
    
    async def monitor_coder_output(self, session_id: str, enable_stage2: bool = False) -> None:
        """
        Monitor Coder JSONL output with automatic retry on failure.
        
        Args:
            session_id: Coder session ID for this run
            enable_stage2: (Deprecated) Stage 2 is now always enabled for coder monitor
        """
        retry_count = 0
        max_retries = 3
        
        while retry_count < max_retries:
            try:
                await self._monitor_loop(session_id, enable_stage2)
                break  # Normal exit
            except asyncio.CancelledError:
                self.coder_logger.info("[MONITOR] Cancelled by orchestrator")
                logger.info("[MONITOR] Cancelled by orchestrator")
                raise
            except Exception as e:
                retry_count += 1
                self.coder_logger.error(f"[MONITOR-ERROR] Unexpected error (attempt {retry_count}/{max_retries}): {e}", exc_info=True)
                logger.error(f"[MONITOR-ERROR] Unexpected error (attempt {retry_count}/{max_retries}): {e}", exc_info=True)
                if retry_count < max_retries:
                    self.coder_logger.info(f"[MONITOR-RESTART] Restarting monitor in 5 seconds...")
                    logger.info(f"[MONITOR-RESTART] Restarting monitor in 5 seconds...")
                    await asyncio.sleep(5)
                else:
                    self.coder_logger.error(f"[MONITOR-FATAL] Max retries exceeded, monitor stopping")
                    logger.error(f"[MONITOR-FATAL] Max retries exceeded, monitor stopping")
                    raise


# Standalone function for backward compatibility
async def monitor_coder_output(orchestrator, session_id: str, enable_stage2: bool = False) -> None:
    """
    Backward compatible function to monitor Coder output.
    Creates an instance of CoderMonitor and runs it.
    
    Args:
        orchestrator: The orchestrator instance
        session_id: Session ID for this run
        enable_stage2: If True, creates Redis tasks
    """
    monitor = CoderMonitor(orchestrator)
    await monitor.monitor_coder_output(session_id, enable_stage2)