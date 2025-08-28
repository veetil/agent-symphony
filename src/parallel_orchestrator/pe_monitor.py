"""
Enhanced PE Monitor with Self-Scheduling Persistence
Monitors PE agent lifecycle and automatically schedules continuation tasks.
"""

import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
import time

logger = logging.getLogger(__name__)


class PEMonitor:
    """
    Enhanced PE Monitor with self-scheduling persistence.
    
    This monitor:
    1. Tracks PE agent lifecycle (sessions, exits)
    2. Self-schedules LOW priority continuation tasks
    3. Maintains session continuity across restarts
    4. Ensures PE persistence without blocking urgent work
    """
    
    def __init__(self, orchestrator, session_id: str):
        """
        Initialize PE Monitor.
        
        Args:
            orchestrator: The orchestrator instance with Redis client
            session_id: The main session ID for this run
        """
        self.orchestrator = orchestrator
        self.session_id = session_id
        # Get agent_id from config (fallback to pe_{session_id})
        self.agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
        self.pe_session_chain: List[str] = []
        self.current_pe_session: Optional[str] = None
        self.continuation_count = 0
        self.max_continuations = 100  # Prevent infinite loops
        self.continuation_delay = 60  # seconds
        self.last_pe_activity = None
        self.pe_exit_detected = False
        self.should_terminate = False
        self.continuation_scheduled = False
        
        # Enhanced tracking systems
        self.feedback_seen = set()  # All feedback IDs  
        self.feedback_by_type = {}  # Type -> count mapping
        self.feedback_by_category = {}  # Category -> feedback list
        self.json_validation_stats = {'success': 0, 'failure': 0}  # JSON validation stats
        
        self.session_transitions = []  # Session change events
        self.session_durations = {}  # Session -> duration
        self.thinking_time_total = 0.0  # Total thinking time
        self.result_count_by_session = {}  # Results per session
        
        self.termination_checks = 0  # Number of termination checks
        self.approval_attempts = []  # Approval event attempts
        self.continuation_triggers = []  # When/why continuations scheduled
        
        self.lines_processed = 0  # Total JSONL lines processed
        self.last_thinking_start = None  # Track thinking duration
        self.monitor_start_time = time.time()  # Monitor start time
        
        # Setup dedicated logger for PE monitor
        self.pe_logger = self._setup_dedicated_logger()
        
        # Load previous state if exists
        self.load_session_state()
        
        self.pe_logger.info("[PE-INIT] PE monitor logger initialized")
        self.pe_logger.info(f"[PE-INIT] Session: {session_id}")
        self.pe_logger.info(f"[PE-INIT] Agent ID: {self.agent_id}")
        self.pe_logger.info(f"[PE-INIT] Continuation count: {self.continuation_count}")
        self.pe_logger.info(f"[PE-INIT] Max continuations: {self.max_continuations}")
        self.pe_logger.info(f"[PE-INIT] Continuation delay: {self.continuation_delay}s")
    
    def _setup_dedicated_logger(self):
        """Setup dedicated logger with file handler for PE monitor."""
        pe_logger = logging.getLogger('pe_monitor')
        pe_logger.setLevel(logging.INFO)
        
        # Create log file in workspace if available, otherwise in current directory
        log_dir = self.orchestrator.workspace if hasattr(self.orchestrator, 'workspace') else Path('.')
        log_file = log_dir / 'pe_monitor.log'
        
        # Create rotating file handler (10MB max, keep 5 backups)
        handler = RotatingFileHandler(
            log_file,
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5
        )
        
        # Set formatter with milliseconds
        formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S.%f'[:-3]  # Include milliseconds
        )
        handler.setFormatter(formatter)
        
        # Clear any existing handlers to avoid duplicates
        pe_logger.handlers.clear()
        pe_logger.addHandler(handler)
        
        # Also log to console at INFO level
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(formatter)
        pe_logger.addHandler(console_handler)
        
        pe_logger.info("[PE-INIT] PE monitor logger initialized")
        pe_logger.info(f"[PE-INIT] Log file: {log_file}")
        
        return pe_logger
    
    async def monitor_pe_feedback_with_persistence(self, enable_stage2: bool = False):
        """
        Enhanced monitor that handles PE persistence through self-scheduling.
        
        Args:
            enable_stage2: If True, creates Redis tasks for hook injection
        """
        # Wrap in retry mechanism
        max_retries = 3
        retry_delay = 5
        
        for attempt in range(max_retries):
            try:
                await self._monitor_loop(enable_stage2)
                break  # Success, exit retry loop
            except asyncio.CancelledError:
                # Don't retry on cancellation
                self.pe_logger.info("[PE-MONITOR] Monitor cancelled, not retrying")
                raise
            except Exception as e:
                self.pe_logger.error(f"[PE-MONITOR-ERROR] Monitor failed on attempt {attempt + 1}: {e}")
                self.pe_logger.error(f"[PE-MONITOR-ERROR] Stack trace:", exc_info=True)
                
                if attempt < max_retries - 1:
                    self.pe_logger.info(f"[PE-MONITOR-RESTART] Retrying in {retry_delay} seconds...")
                    await asyncio.sleep(retry_delay)
                else:
                    self.pe_logger.error(f"[PE-MONITOR-FATAL] Max retries ({max_retries}) exceeded")
                    raise
    
    async def _monitor_loop(self, enable_stage2: bool = False):
        """Internal monitoring loop that can be retried on failure."""
        stage = "STAGE2" if enable_stage2 else "STAGE1"
        self.pe_logger.info(f"[PE-WAKE] Starting enhanced PE monitor with persistence")
        self.pe_logger.info(f"[PE-WAKE] Stage: {stage}")
        self.pe_logger.info(f"[PE-WAKE] JSONL file: {self.orchestrator.comm_dir / f'{self.agent_id}.jsonl'}")
        
        # Start concurrent tasks
        tasks = []
        
        # Task 1: Monitor PE exit and schedule continuations
        exit_monitor_task = asyncio.create_task(
            self.monitor_pe_exit_and_schedule()
        )
        tasks.append(exit_monitor_task)
        
        # Task 2: Monitor feedback files (existing functionality)
        feedback_monitor_task = asyncio.create_task(
            self.monitor_feedback_files(enable_stage2)
        )
        tasks.append(feedback_monitor_task)
        
        # Task 3: Monitor termination signals
        termination_monitor_task = asyncio.create_task(
            self.monitor_termination()
        )
        tasks.append(termination_monitor_task)
        
        # Task 4: Heartbeat mechanism
        heartbeat_task = asyncio.create_task(
            self._heartbeat_loop()
        )
        tasks.append(heartbeat_task)
        
        try:
            # Wait for any task to complete or termination
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            self.pe_logger.info(f"[PE-ERROR] Monitor cancelled")
        finally:
            # Cancel all tasks
            for task in tasks:
                if not task.done():
                    task.cancel()
            
            # Save state for recovery
            self.save_session_state()
            
            # Final summary
            self._log_final_summary()
            
            self.pe_logger.info(f"[PE-MONITOR] Monitor stopped")
            self.pe_logger.info(f"[PE-MONITOR] Total continuations: {self.continuation_count}")
    
    async def _heartbeat_loop(self):
        """Heartbeat mechanism to log periodic status updates."""
        heartbeat_count = 0
        while not self.should_terminate:
            await asyncio.sleep(30)  # 30 second intervals
            heartbeat_count += 1
            
            # Calculate runtime
            runtime = time.time() - self.monitor_start_time
            runtime_str = time.strftime('%H:%M:%S', time.gmtime(runtime))
            
            # Get current status
            last_activity_ago = "N/A"
            if self.last_pe_activity:
                last_activity_ago = f"{(datetime.now() - self.last_pe_activity).total_seconds():.1f}s ago"
            
            self.pe_logger.info(f"[PE-HEARTBEAT] Monitor alive - Check #{heartbeat_count}, Runtime: {runtime_str}")
            self.pe_logger.info(f"[PE-HEARTBEAT] Lines: {self.lines_processed}, Sessions: {len(self.pe_session_chain)}, " +
                              f"Feedback: {sum(self.feedback_by_type.values())}, Continuations: {self.continuation_count}")
            self.pe_logger.info(f"[PE-HEARTBEAT] Current state: {'monitoring' if not self.pe_exit_detected else 'waiting'}, " +
                              f"Last activity: {last_activity_ago}")
            self.pe_logger.info(f"[PE-HEARTBEAT] Memory usage: feedback_cache={len(self.feedback_seen)}, " +
                              f"session_chain={len(self.pe_session_chain)}")
    
    async def monitor_pe_exit_and_schedule(self):
        """
        Monitor PE JSONL for exit events and self-schedule continuation.
        """
        self.pe_logger.info("[PE-PERSISTENCE] Starting PE exit monitor")
        # Use agent_id for consistent JSONL filename
        pe_jsonl_path = self.orchestrator.comm_dir / f"{self.agent_id}.jsonl"
        last_line_processed = 0
        
        while not self.should_terminate:
            try:
                if pe_jsonl_path.exists():
                    # Log file statistics periodically
                    file_size = pe_jsonl_path.stat().st_size
                    self.pe_logger.info(f"[PE-FILE] Checking {pe_jsonl_path.name} (size: {file_size:,} bytes)")
                    
                    with open(pe_jsonl_path, 'r') as f:
                        lines = f.readlines()
                        
                        # Log new lines detection
                        new_lines = len(lines) - last_line_processed
                        if new_lines > 0:
                            self.pe_logger.info(f"[PE-PROCESSING] Found {new_lines} new lines to process")
                        
                        # Process new lines since last check
                        for line_num in range(last_line_processed, len(lines)):
                            line = lines[line_num]
                            self.lines_processed += 1
                            
                            # Log line processing
                            line_size = len(line)
                            self.pe_logger.info(f"[PE-LINE] Processing line {line_num + 1} ({line_size} bytes)")
                            
                            try:
                                event = json.loads(line.strip())
                                event_type = event.get('type', 'unknown')
                                
                                # Log event type
                                self.pe_logger.info(f"[PE-LINE] Type: {event_type}")
                                
                                # Process different event types
                                await self._process_jsonl_event(event, line_num)
                                
                            except json.JSONDecodeError as e:
                                self.pe_logger.error(f"[PE-ERROR] JSON decode error on line {line_num + 1}: {e}")
                            except Exception as e:
                                self.pe_logger.error(f"[PE-ERROR] Error processing line {line_num + 1}: {e}")
                        
                        last_line_processed = len(lines)
                        self.last_pe_activity = datetime.now()
                
                # Check every 5 seconds
                await asyncio.sleep(5)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.pe_logger.error(f"[PE-ERROR] Error in exit monitor: {e}")
                await asyncio.sleep(5)
    
    async def _process_jsonl_event(self, event: Dict[str, Any], line_num: int):
        """Process a single JSONL event with detailed logging."""
        event_type = event.get('type', 'unknown')
        
        # Track PE session for continuity
        if event.get('session_id'):
            old_session = self.current_pe_session
            self.current_pe_session = event['session_id']
            if old_session != self.current_pe_session:
                self.pe_session_chain.append(self.current_pe_session)
                
                # Track session transition
                transition_time = datetime.now()
                if old_session:
                    # Calculate duration of previous session
                    if old_session in self.session_durations:
                        duration = (transition_time - self.session_durations[old_session]['start']).total_seconds()
                        self.session_durations[old_session]['duration'] = duration
                        self.pe_logger.info(f"[PE-SESSION] Previous session {old_session[:8]}... duration: {duration:.2f}s")
                
                # Start tracking new session
                self.session_durations[self.current_pe_session] = {
                    'start': transition_time,
                    'duration': 0
                }
                self.session_transitions.append({
                    'from': old_session,
                    'to': self.current_pe_session,
                    'time': transition_time
                })
                
                self.pe_logger.info(f"[PE-SESSION] New session: {self.current_pe_session[:8]}...")
                # Update Redis for Coder monitor
                self.update_redis_session()
        
        # Process thinking events
        if event_type == 'thinking':
            self.last_thinking_start = time.time()
            self.pe_logger.info(f"[PE-THINKING] PE agent is thinking...")
        
        # Process result events
        elif event_type == 'result':
            # Track thinking time if we had one
            if self.last_thinking_start:
                thinking_duration = time.time() - self.last_thinking_start
                self.thinking_time_total += thinking_duration
                self.pe_logger.info(f"[PE-THINKING] Thinking duration: {thinking_duration:.2f}s")
                self.last_thinking_start = None
            
            # Log result processing
            result_text = event.get('result', '')
            result_size = len(result_text)
            self.pe_logger.info(f"[PE-RESULT] Result detected ({result_size} bytes)")
            
            # Track results by session
            if self.current_pe_session:
                if self.current_pe_session not in self.result_count_by_session:
                    self.result_count_by_session[self.current_pe_session] = 0
                self.result_count_by_session[self.current_pe_session] += 1
            
            # Try to extract JSON
            is_approved = False
            feedback_type = None
            
            if result_text:
                self.pe_logger.info(f"[PE-RESULT] Extracting JSON from result...")
                self.pe_logger.info(f"[PE-RESULT] Result preview: {result_text[:200]}..." if len(result_text) > 200 else f"[PE-RESULT] Result: {result_text}")
                
                try:
                    result_data = json.loads(result_text)
                    self.json_validation_stats['success'] += 1
                    self.pe_logger.info(f"[PE-JSON] Valid JSON extracted")
                    
                    # Validate against PE schema
                    required_fields = ['feedback_type', 'message', 'termination_signal', 'is_error']
                    present_fields = [f for f in required_fields if f in result_data]
                    missing_fields = [f for f in required_fields if f not in result_data]
                    
                    self.pe_logger.info(f"[PE-JSON] Required fields present: {len(present_fields)}/4")
                    if missing_fields:
                        self.pe_logger.warning(f"[PE-JSON] Missing fields: {missing_fields}")
                    
                    # Extract feedback info
                    feedback_type = result_data.get('feedback_type')
                    message = result_data.get('message', '')
                    category = result_data.get('category', 'unknown')
                    priority = result_data.get('priority', 'normal')
                    termination_signal = result_data.get('termination_signal', False)
                    is_error = result_data.get('is_error', False)
                    
                    # Track feedback
                    if feedback_type:
                        self.pe_logger.info(f"[PE-FEEDBACK] Type: {feedback_type}, Category: {category}, Priority: {priority}")
                        self.pe_logger.info(f"[PE-FEEDBACK] Termination: {termination_signal}, Error: {is_error}")
                        
                        # Update tracking
                        if feedback_type not in self.feedback_by_type:
                            self.feedback_by_type[feedback_type] = 0
                        self.feedback_by_type[feedback_type] += 1
                        
                        if category not in self.feedback_by_category:
                            self.feedback_by_category[category] = []
                        self.feedback_by_category[category].append({
                            'type': feedback_type,
                            'message': message[:100],
                            'time': datetime.now()
                        })
                        
                        # Check for approval
                        is_approved = (feedback_type == 'approved')
                    
                except (json.JSONDecodeError, TypeError) as e:
                    self.json_validation_stats['failure'] += 1
                    self.pe_logger.warning(f"[PE-JSON] Failed to extract JSON: {e}")
                    self.pe_logger.info(f"[PE-RESULT] PE returned non-JSON response")
            
            # Handle approval or continuation
            if is_approved:
                self.pe_logger.info(f"[PE-TERMINATION] 🎉 PE APPROVED - workflow complete")
                self.approval_attempts.append(datetime.now())
                self.pe_exit_detected = True
                
                # Update termination controller
                if hasattr(self.orchestrator, 'termination_controller') and self.orchestrator.termination_controller:
                    self.orchestrator.termination_controller.update_pe_state(
                        termination_signal=True,
                        feedback_type="approved"
                    )
                    self.pe_logger.info(f"[PE-TERMINATION] ✅ Updated termination controller with PE approval")
                
                # Set Redis keys
                if self.orchestrator.redis_client:
                    self.orchestrator.redis_client.client.set("PE_TERMINATION_SIGNAL", "true")
                    self.orchestrator.redis_client.client.set("PE_FEEDBACK_TYPE", "approved")
                    self.pe_logger.info(f"[PE-TERMINATION] ✅ Set PE_TERMINATION_SIGNAL=true in Redis")
                
                self.should_terminate = True
                return
            else:
                # PE exit detected (non-approval)
                if feedback_type:
                    self.pe_logger.info(f"[PE-CONTINUATION] PE exit detected after '{feedback_type}' feedback")
                else:
                    self.pe_logger.info(f"[PE-CONTINUATION] PE exit detected (non-JSON response)")
                
                # Schedule continuation if not already done
                if not self.continuation_scheduled:
                    self.continuation_scheduled = True
                    self.continuation_triggers.append({
                        'trigger': 'result_exit',
                        'feedback_type': feedback_type,
                        'time': datetime.now()
                    })
                    asyncio.create_task(self.schedule_pe_continuation())
                                        
    
    async def schedule_pe_continuation(self):
        """
        Self-schedule a LOW PRIORITY continuation task for PE to resume monitoring.
        
        CRITICAL: Continuation tasks are LOW priority and NOT hook eligible.
        This ensures they don't block urgent Coder feedback requests.
        """
        try:
            # Check continuation limit
            if self.continuation_count >= self.max_continuations:
                self.pe_logger.warning(f"[PE-CONTINUATION] Max continuations ({self.max_continuations}) reached")
                return
            
            # Check if workflow is still active
            if await self.check_workflow_terminated():
                self.pe_logger.info("[PE-CONTINUATION] Workflow terminated, skipping continuation")
                return
            
            # Log continuation scheduling details
            if self.current_pe_session:
                session_info = f"Previous session: {self.current_pe_session[:8]}..."
                if self.current_pe_session in self.session_durations:
                    duration = self.session_durations[self.current_pe_session].get('duration', 0)
                    if duration > 0:
                        session_info += f", Duration: {duration:.2f}s"
            else:
                session_info = "No previous session"
            
            # Wait for delay period
            self.pe_logger.info(f"[PE-CONTINUATION] Exit detected, scheduling check #{self.continuation_count + 1} in {self.continuation_delay}s")
            self.pe_logger.info(f"[PE-CONTINUATION] {session_info}")
            self.pe_logger.info(f"[PE-CONTINUATION] Priority: LOW (yields to HIGH priority Coder tasks)")
            
            await asyncio.sleep(self.continuation_delay)
            
            # Re-check termination after delay
            if await self.check_workflow_terminated():
                self.pe_logger.info("[PE-CONTINUATION] Workflow terminated during delay, skipping")
                return
            
            # Create LOW PRIORITY continuation task
            self.continuation_count += 1
            continuation_task = self.create_continuation_task()
            
            # Push to PE queue
            queue_name = 'pe_agent:tasks'
            try:
                redis_client = self.orchestrator.redis_client
                task_json = json.dumps(continuation_task)
                
                # Push task to queue
                redis_client.client.rpush(queue_name, task_json)
                
                # Store session state in Redis for recovery
                self.save_session_state()
                
                # Log detailed task information
                self.pe_logger.info(f"[PE-CONTINUATION] ✅ Created continuation task #{self.continuation_count}")
                self.pe_logger.info(f"[PE-CONTINUATION] Task ID: {continuation_task['id']}")
                self.pe_logger.info(f"[PE-CONTINUATION] Task type: {continuation_task['type']}")
                self.pe_logger.info(f"[PE-CONTINUATION] Priority: {continuation_task['priority'].upper()}")
                self.pe_logger.info(f"[PE-CONTINUATION] Hook eligible: {'YES' if continuation_task['hook_eligible'] else 'NO'}")
                self.pe_logger.info(f"[PE-CONTINUATION] Session continuity: {self.current_pe_session[:8] if self.current_pe_session else 'new'}...")
                self.pe_logger.info(f"[PE-CONTINUATION] Queue: {queue_name}")
                
            except Exception as e:
                self.pe_logger.error(f"[PE-ERROR] Failed to create continuation task: {e}")
        finally:
            # Reset flag for next cycle
            self.continuation_scheduled = False
    
    def create_continuation_task(self) -> Dict[str, Any]:
        """
        Create a LOW PRIORITY continuation task for PE to resume monitoring.
        
        CRITICAL DESIGN DECISIONS:
        - Priority: LOW (so Coder feedback takes precedence)
        - Hook Eligible: FALSE (not urgent, just filling gaps)
        - Purpose: Prevent blank periods, not interrupt urgent work
        """
        task = {
            "id": f"pe_continue_{self.session_id}_{self.continuation_count}_{datetime.now().timestamp()}",
            "type": "continue_monitoring",
            "hook_eligible": False,  # NEVER hook eligible - maintenance only
            "priority": "low",  # LOW priority - yields to Coder feedback
            "message": self.build_continuation_prompt(),
            "pe_session_id": self.current_pe_session,  # Resume with same session
            "data": {
                "continuation": True,
                "continuation_count": self.continuation_count,
                "previous_session": self.current_pe_session,
                "session_chain": self.pe_session_chain[-5:],  # Last 5 sessions for context
                "workspace": str(self.orchestrator.workspace)
            },
            "timestamp": datetime.now().isoformat()
        }
        return task
    
    def build_continuation_prompt(self) -> str:
        """
        Build the continuation prompt for PE agent with JSON enforcement.
        """
        # Get JSON enforcement from PE config
        json_enforcement = self.orchestrator.pe_config.get('prompt', {}).get('json_enforcement', '')
        
        return f"""
Continue monitoring the Coder agent's work.

This is continuation #{self.continuation_count} of your monitoring session.
The Coder agent is still working on implementing your previous feedback.

**Your Role:**
- Monitor the Coder's progress
- Wait for the next feedback request
- Provide detailed review when requested
- Only approve when the implementation is complete and bug-free

**Current Status:**
- Workspace: {self.orchestrator.workspace}
- Session continuity maintained
- Previous feedback has been delivered

**Note:** This is a low-priority continuation task. If the Coder requests
feedback while you're running, that high-priority request will be processed
immediately after you exit.

**Instructions:**
1. Check for any new changes in the workspace
2. Wait for the Coder to request feedback
3. When feedback is requested, provide thorough review
4. Continue monitoring until task is fully complete

Remember: Only send "approved" when the implementation meets all requirements and is production-ready.

{json_enforcement}
"""
    
    async def monitor_feedback_files(self, enable_stage2: bool):
        """
        Monitor BOTH PE feedback sources: feedback.json files AND JSONL type:result entries.
        Uses deduplication to prevent processing the same feedback twice.
        """
        from .feedback_deduplicator import FeedbackDeduplicator, extract_json_from_text
        
        stage = "STAGE2" if enable_stage2 else "STAGE1"
        self.pe_logger.info(f"[{stage}-FEEDBACK] Starting enhanced feedback monitor (file + JSONL)")
        
        # Initialize deduplicator
        deduplicator = FeedbackDeduplicator(self.orchestrator.redis_client)
        
        check_count = 0
        feedback_count = 0
        processed_jsonl_lines = set()  # Track which JSONL lines we've processed
        
        # Wait for PE to start
        self.pe_logger.info(f"[{stage}-FEEDBACK] Waiting 15 seconds for PE to start...")
        await asyncio.sleep(15)
        
        while not self.should_terminate:
            check_count += 1
            
            # 1. Check for PE feedback file - use agent_id
            feedback_file = self.orchestrator.comm_dir / f"{self.agent_id}_feedback.json"
            
            if feedback_file.exists():
                try:
                    with open(feedback_file, 'r') as f:
                        feedback_data = json.load(f)
                    
                    # Check for duplicates
                    if not deduplicator.is_duplicate(feedback_data):
                        feedback_count += 1
                        self.pe_logger.info(f"[{stage}-FEEDBACK] ✓ Found feedback #{feedback_count} from FILE")
                        self.pe_logger.info(f"[{stage}-FEEDBACK] Content: {json.dumps(feedback_data, indent=2)}")
                        
                        # Process the feedback
                        await self._process_feedback(feedback_data, feedback_count, stage, enable_stage2)
                        
                        # Mark as processed
                        deduplicator.mark_processed(feedback_data)
                    else:
                        self.pe_logger.info(f"[{stage}-FEEDBACK] Skipping duplicate feedback from file")
                    
                    # Move file to avoid re-processing
                    processed_file = feedback_file.with_suffix('.processed')
                    feedback_file.rename(processed_file)
                    self.pe_logger.info(f"[{stage}-FEEDBACK] Moved to: {processed_file}")
                    
                except Exception as e:
                    self.pe_logger.error(f"[{stage}-FEEDBACK] Error reading file: {e}")
            
            # 2. Check PE JSONL for type:result entries
            jsonl_file = self.orchestrator.comm_dir / f"{self.agent_id}.jsonl"
            
            if jsonl_file.exists():
                try:
                    with open(jsonl_file, 'r') as f:
                        for line_no, line in enumerate(f):
                            # Skip already processed lines
                            if line_no in processed_jsonl_lines:
                                continue
                            
                            line = line.strip()
                            if not line:
                                continue
                            
                            try:
                                entry = json.loads(line)
                                
                                # Look for type:result entries
                                if entry.get('type') == 'result' and entry.get('result'):
                                    result_text = entry.get('result', '')
                                    
                                    # Try to extract JSON feedback from result
                                    feedback_data = extract_json_from_text(result_text)
                                    
                                    if feedback_data and 'feedback_type' in feedback_data:
                                        # Valid feedback found - check for duplicates
                                        if not deduplicator.is_duplicate(feedback_data):
                                            feedback_count += 1
                                            self.pe_logger.info(f"[{stage}-FEEDBACK] ✓ Found feedback #{feedback_count} from JSONL line {line_no}")
                                            self.pe_logger.info(f"[{stage}-FEEDBACK] Type: {feedback_data.get('feedback_type')}, Category: {feedback_data.get('category')}")
                                            
                                            # Process the feedback
                                            await self._process_feedback(feedback_data, feedback_count, stage, enable_stage2)
                                            
                                            # Mark as processed
                                            deduplicator.mark_processed(feedback_data)
                                        else:
                                            self.pe_logger.debug(f"[{stage}-FEEDBACK] Skipping duplicate feedback from JSONL line {line_no}")
                                        
                                        # Mark line as processed regardless
                                        processed_jsonl_lines.add(line_no)
                                
                            except json.JSONDecodeError:
                                self.pe_logger.debug(f"Failed to parse JSONL line {line_no}")
                            except Exception as e:
                                self.pe_logger.error(f"Error processing JSONL line {line_no}: {e}")
                
                except Exception as e:
                    self.pe_logger.error(f"[{stage}-FEEDBACK] Error reading JSONL: {e}")
            
            # Log status periodically
            if check_count % 6 == 0:
                stats = deduplicator.get_stats()
                self.pe_logger.info(f"[{stage}-FEEDBACK] Check #{check_count}, Feedback: {feedback_count}, "
                          f"JSONL lines processed: {len(processed_jsonl_lines)}, "
                          f"Cache size: {stats.get('memory_cache_size', 0)}")
            
            await asyncio.sleep(10)
    
    async def _process_feedback(self, feedback_data: dict, feedback_count: int, stage: str, enable_stage2: bool):
        """
        Process a single feedback item (shared by file and JSONL monitoring).
        """
        # Check if this is an approval signal
        if feedback_data.get("feedback_type") == "approved":
            self.pe_logger.info(f"[{stage}-FEEDBACK] 🎉 PE APPROVAL detected")
            
            # CRITICAL: Update termination controller with PE approval
            if hasattr(self.orchestrator, 'termination_controller') and self.orchestrator.termination_controller:
                self.orchestrator.termination_controller.update_pe_state(
                    termination_signal=True,
                    feedback_type="approved"
                )
                self.pe_logger.info(f"[{stage}-FEEDBACK] ✅ Updated termination controller with PE approval")
            
            # Also set Redis key directly for redundancy
            if self.orchestrator.redis_client:
                self.orchestrator.redis_client.client.set("PE_TERMINATION_SIGNAL", "true")
                self.orchestrator.redis_client.client.set("PE_FEEDBACK_TYPE", "approved")
                self.pe_logger.info(f"[{stage}-FEEDBACK] ✅ Set PE_TERMINATION_SIGNAL=true in Redis")
            
            self.should_terminate = True
        
        # Stage 2: Create Redis task for hook injection
        if enable_stage2:
            self.pe_logger.info(f"[{stage}-FEEDBACK] Creating Redis task for Coder...")
            # Import the task creation function
            from .agent_runners import create_hook_eligible_task
            task_created = create_hook_eligible_task(
                self.orchestrator,
                self.session_id,
                feedback_data,
                feedback_count
            )
            if task_created:
                self.pe_logger.info(f"[{stage}-FEEDBACK] ✅ Redis task created")
    
    async def monitor_termination(self):
        """
        Monitor for termination signals.
        """
        while not self.should_terminate:
            self.termination_checks += 1
            if await self.check_workflow_terminated():
                self.pe_logger.info("[PE-TERMINATION] Termination signal detected")
                self.should_terminate = True
                break
            await asyncio.sleep(5)
    
    async def check_workflow_terminated(self) -> bool:
        """
        Check if the workflow has been terminated.
        """
        if not hasattr(self.orchestrator, 'redis_client') or not self.orchestrator.redis_client:
            return False
        
        try:
            redis = self.orchestrator.redis_client.client
            
            # Check multiple termination signals
            if redis.get("WORKFLOW_TERMINATED") == "true":
                return True
            if redis.get("CODER_TASK_COMPLETE") == "true":
                # Check if PE approved
                if redis.get("PE_APPROVED") == "true":
                    return True
            if redis.get("PE_TERMINATION_SIGNAL") == "true":
                return True
                
        except Exception as e:
            self.pe_logger.debug(f"[PE-MONITOR] Error checking termination: {e}")
        
        return False
    
    def save_session_state(self):
        """
        Save PE session state to Redis for recovery.
        """
        if not hasattr(self.orchestrator, 'redis_client') or not self.orchestrator.redis_client:
            return
        
        try:
            redis = self.orchestrator.redis_client.client
            
            state = {
                "current_session": self.current_pe_session,
                "session_chain": self.pe_session_chain,
                "continuation_count": self.continuation_count,
                "last_activity": datetime.now().isoformat()
            }
            
            # Save state with expiration (24 hours)
            redis.setex(
                f"pe_monitor:state:{self.session_id}",
                86400,  # 24 hours
                json.dumps(state)
            )
            
            self.pe_logger.debug(f"[PE-MONITOR] Saved state: continuation #{self.continuation_count}")
            
        except Exception as e:
            self.pe_logger.error(f"[PE-MONITOR] Failed to save state: {e}")
    
    def load_session_state(self) -> bool:
        """
        Load PE session state from Redis if exists.
        """
        if not hasattr(self.orchestrator, 'redis_client') or not self.orchestrator.redis_client:
            return False
        
        try:
            redis = self.orchestrator.redis_client.client
            
            state_json = redis.get(f"pe_monitor:state:{self.session_id}")
            if state_json:
                state = json.loads(state_json)
                self.current_pe_session = state.get("current_session")
                self.pe_session_chain = state.get("session_chain", [])
                self.continuation_count = state.get("continuation_count", 0)
                self.pe_logger.info(f"[PE-MONITOR] Loaded state: continuation #{self.continuation_count}")
                return True
                
        except Exception as e:
            self.pe_logger.error(f"[PE-MONITOR] Failed to load state: {e}")
        
        return False
    
    def update_redis_session(self):
        """
        Update current PE session in Redis for Coder monitor.
        """
        if not hasattr(self.orchestrator, 'redis_client') or not self.orchestrator.redis_client:
            return
        
        try:
            if self.current_pe_session:
                redis = self.orchestrator.redis_client.client
                redis.set("pe_sessions:current", self.current_pe_session)
                self.pe_logger.debug(f"[PE-MONITOR] Updated Redis session: {self.current_pe_session[:8]}...")
        except Exception as e:
            self.pe_logger.error(f"[PE-MONITOR] Failed to update Redis session: {e}")
    
    def _log_final_summary(self):
        """Log comprehensive end-of-run summary."""
        runtime = time.time() - self.monitor_start_time
        runtime_str = time.strftime('%H:%M:%S', time.gmtime(runtime))
        
        self.pe_logger.info("[PE-FINAL-SUMMARY] ===== PE Monitor Summary =====")
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Total runtime: {runtime_str}")
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] JSONL lines processed: {self.lines_processed}")
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Sessions tracked: {len(self.pe_session_chain)}")
        
        # Feedback summary
        total_feedback = sum(self.feedback_by_type.values())
        feedback_breakdown = ", ".join([f"{k}: {v}" for k, v in self.feedback_by_type.items()])
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Feedback events: {total_feedback} ({feedback_breakdown})")
        
        # JSON validation stats
        total_validations = self.json_validation_stats['success'] + self.json_validation_stats['failure']
        if total_validations > 0:
            success_rate = (self.json_validation_stats['success'] / total_validations) * 100
            self.pe_logger.info(f"[PE-FINAL-SUMMARY] JSON validation: {success_rate:.1f}% success rate")
        
        # Continuation summary
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Continuations scheduled: {self.continuation_count}")
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Termination checks: {self.termination_checks}")
        
        # Thinking time
        if self.thinking_time_total > 0:
            self.pe_logger.info(f"[PE-FINAL-SUMMARY] Total thinking time: {self.thinking_time_total:.2f}s")
        
        # Session details
        if self.session_durations:
            avg_duration = sum(s.get('duration', 0) for s in self.session_durations.values()) / len(self.session_durations)
            self.pe_logger.info(f"[PE-FINAL-SUMMARY] Average session duration: {avg_duration:.2f}s")
        
        # Final state
        final_state = "TERMINATED" if self.should_terminate else "STOPPED"
        if self.pe_exit_detected and any('approved' in str(a) for a in self.approval_attempts):
            final_state += " (PE approved)"
        elif self.pe_exit_detected:
            final_state += " (PE exited)"
        self.pe_logger.info(f"[PE-FINAL-SUMMARY] Final state: {final_state}")
        
        # Category breakdown
        if self.feedback_by_category:
            self.pe_logger.info(f"[PE-FINAL-SUMMARY] Feedback categories: {list(self.feedback_by_category.keys())}")


async def monitor_pe_with_persistence(orchestrator, session_id: str, enable_stage2: bool = False) -> None:
    """
    Enhanced PE monitor entry point with self-scheduling persistence.
    
    This replaces the old monitor_pe_feedback_stage1 function.
    
    Args:
        orchestrator: The orchestrator instance
        session_id: The session ID for this PE run
        enable_stage2: If True, creates Redis tasks for hook injection
    """
    # Create enhanced monitor instance
    pe_monitor = PEMonitor(orchestrator, session_id)
    
    # Run enhanced monitoring with persistence
    await pe_monitor.monitor_pe_feedback_with_persistence(enable_stage2)