"""
Task Polling Manager for ML Agents
Implements continuous Redis polling with priority handling and end-of-task management
"""

import asyncio
import json
import time
import logging
import subprocess
from typing import Dict, Any, Optional, List
from enum import Enum
import redis
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

class TaskPriority(Enum):
    HIGH = 1  # Inter-agent requests (PE feedback)
    LOW = 2   # Self-recurring tasks

class AgentState(Enum):
    IDLE = "idle"
    BUSY = "busy"
    POLLING = "polling"
    COMPLETED = "completed"

class TaskPollingManager:
    """Manages continuous task polling from Redis with priority handling"""
    
    def __init__(self, redis_client: redis.Redis, agent_id: str, agent_type: str = "coder",
                 workspace_dir: str = None, session_id: str = None):
        self.redis = redis_client
        self.agent_id = agent_id
        self.agent_type = agent_type
        self.task_queue = "ml_task_queue"
        self.state_key = f"agent_state:{agent_id}"
        self.polling_interval = 1.0  # seconds
        self.is_polling = False
        self.current_task = None
        
        # Session and workspace configuration
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
        self.workspace_dir = Path(workspace_dir) if workspace_dir else Path("/tmp/agent_symphony")
        self.comm_dir = self.workspace_dir / "communication"
        self.comm_dir.mkdir(parents=True, exist_ok=True)
        
        # Agent configuration storage
        self.agent_config = {}
        self.agent_prompt = ""
        
        # Priority configuration
        self.priority_weights = {
            TaskPriority.HIGH: 10,
            TaskPriority.LOW: 1
        }
        
        # Retry configuration for agent invocation
        self.max_retries = 3
        self.retry_delay = 5.0
    
    def set_agent_config(self, config: Dict[str, Any], prompt: str = None):
        """Store agent configuration for re-invocation"""
        self.agent_config = config
        if prompt:
            self.agent_prompt = prompt
        
    async def start_polling(self):
        """Start continuous polling loop"""
        self.is_polling = True
        self._set_state(AgentState.POLLING)
        logger.info(f"🔄 {self.agent_id} started polling")
        
        while self.is_polling:
            try:
                # Check for end-of-task signal
                if self._check_end_of_task():
                    logger.info(f"✅ {self.agent_id} reached end-of-task, continuing to poll for feedback")
                
                # Get next task based on priority
                task = await self._get_next_task()
                
                if task:
                    await self._process_task(task)
                else:
                    await asyncio.sleep(self.polling_interval)
                    
            except Exception as e:
                logger.error(f"Polling error for {self.agent_id}: {e}")
                await asyncio.sleep(self.polling_interval)
    
    def _check_end_of_task(self) -> bool:
        """Check if agent has signaled completion"""
        if self.agent_type == "coder":
            return self.redis.get("coder_task_complete") == b"true"
        else:
            return self.redis.get("pe_task_approved") == b"true"
    
    async def _get_next_task(self) -> Optional[Dict]:
        """Get next task from queue based on priority"""
        # Scan queue for tasks
        queue_length = self.redis.llen(self.task_queue)
        if queue_length == 0:
            return None
        
        high_priority_tasks = []
        low_priority_tasks = []
        
        # Categorize tasks by priority
        for i in range(min(queue_length, 10)):  # Check first 10 tasks
            task_json = self.redis.lindex(self.task_queue, i)
            if not task_json:
                continue
                
            try:
                task = json.loads(task_json)
                
                # Check if task is for this agent
                if task.get("target_agent") != self.agent_type:
                    continue
                
                # Categorize by priority
                priority = task.get("priority", 2)
                if priority == 1:
                    high_priority_tasks.append((i, task))
                else:
                    low_priority_tasks.append((i, task))
                    
            except json.JSONDecodeError:
                logger.error(f"Invalid task JSON at index {i}")
                continue
        
        # Select task based on priority
        selected_task = None
        selected_index = None
        
        if high_priority_tasks:
            selected_index, selected_task = high_priority_tasks[0]
            logger.info(f"📌 Selected HIGH priority task: {selected_task.get('type')}")
        elif low_priority_tasks and not self._check_end_of_task():
            # Only take low priority tasks if not at end-of-task
            selected_index, selected_task = low_priority_tasks[0]
            logger.info(f"📋 Selected LOW priority task: {selected_task.get('type')}")
        
        # Remove selected task from queue
        if selected_task and selected_index is not None:
            # Use LREM to remove the specific task
            self.redis.lrem(self.task_queue, 1, json.dumps(selected_task))
            return selected_task
        
        return None
    
    async def _process_task(self, task: Dict):
        """Process a task"""
        self.current_task = task
        self._set_state(AgentState.BUSY)
        
        task_id = task.get("id")
        task_type = task.get("type")
        
        logger.info(f"🔧 {self.agent_id} processing task {task_id} of type {task_type}")
        
        try:
            # Handle different task types
            if task_type == "pe_feedback":
                await self._handle_feedback_task(task)
            elif task_type == "recurring_review" and self.agent_type == "pe":
                await self._handle_recurring_review(task)
            elif task_type == "continue_work" and self.agent_type == "coder":
                await self._handle_continue_work(task)
            else:
                logger.warning(f"Unknown task type: {task_type}")
                
        except Exception as e:
            logger.error(f"Error processing task {task_id}: {e}")
        finally:
            self.current_task = None
            self._set_state(AgentState.POLLING)
    
    async def _handle_feedback_task(self, task: Dict):
        """Handle PE feedback with proper injection and re-invocation"""
        feedback_data = task.get("data", {})
        
        # Extract feedback details
        feedback_type = feedback_data.get("feedback_type", "optimization")
        message = feedback_data.get("message", "")
        category = feedback_data.get("category", "general")
        priority = feedback_data.get("priority", "normal")
        
        logger.info(f"📋 Processing PE feedback: {feedback_type} - {category}")
        
        # If this is feedback after completion, reset completion flag
        if self._check_end_of_task():
            logger.info("📨 Received feedback after completion, resetting completion flag")
            if self.agent_type == "coder":
                self.redis.set("coder_task_complete", "false")
        
        if self.agent_type == "coder":
            # Re-invoke Coder with feedback injected
            await self._reinvoke_coder_with_feedback(feedback_data)
        
        # Mark task as processed
        self._mark_task_processed(task.get("id"))
    
    async def _handle_recurring_review(self, task: Dict):
        """Handle recurring PE review with actual agent re-invocation"""
        if self._check_end_of_task():
            logger.info("PE has approved, skipping recurring review")
            return
        
        logger.info("📋 Processing recurring PE review")
        
        if self.agent_type == "pe":
            # Re-invoke PE agent for review
            await self._reinvoke_pe_for_review()
        
        # Mark task as processed
        self._mark_task_processed(task.get("id"))
    
    async def _handle_continue_work(self, task: Dict):
        """Handle Coder continue work with actual re-invocation"""
        if self._check_end_of_task():
            logger.info("Coder has completed, skipping continue work")
            return
        
        logger.info("🔧 Processing Coder continuation")
        
        if self.agent_type == "coder":
            # Re-invoke Coder to continue work
            await self._reinvoke_coder_for_continuation()
        
        # Mark task as processed
        self._mark_task_processed(task.get("id"))
    
    async def _reinvoke_coder_with_feedback(self, feedback_data: Dict):
        """Re-invoke Coder agent with PE feedback injected"""
        logger.info("🔄 Re-invoking Coder with PE feedback")
        
        # Build enhanced prompt with feedback
        feedback_prompt = f"""
IMPORTANT: Performance Engineering Feedback Received!

Feedback Type: {feedback_data.get('feedback_type', 'optimization')}
Category: {feedback_data.get('category', 'general')}
Priority: {feedback_data.get('priority', 'normal')}

Message: {feedback_data.get('message', '')}

Please address this feedback in your implementation:
1. Review the feedback carefully
2. Make the necessary optimizations or corrections
3. Update the code accordingly
4. Document the changes made

Continue with your task while incorporating this feedback.
"""
        
        # Combine with original prompt
        enhanced_prompt = self.agent_prompt + "\n\n" + feedback_prompt
        
        # Re-invoke Coder
        await self._invoke_claude_agent(
            prompt=enhanced_prompt,
            agent_type="coder",
            context="feedback_processing"
        )
    
    async def _reinvoke_coder_for_continuation(self):
        """Re-invoke Coder to continue work"""
        logger.info("🔄 Re-invoking Coder for continuation")
        
        # Read current state from JSONL
        current_state = await self._read_agent_state("coder")
        
        continuation_prompt = f"""
Continue with your ML implementation task.

Current Progress:
- Files created: {current_state.get('files_created', 0)}
- Last action: {current_state.get('last_action', 'Unknown')}

Please continue where you left off and complete any remaining work.
Focus on:
1. Completing any unfinished implementations
2. Adding optimizations
3. Ensuring all requirements are met
"""
        
        # Combine with original prompt
        enhanced_prompt = self.agent_prompt + "\n\n" + continuation_prompt
        
        # Re-invoke Coder
        await self._invoke_claude_agent(
            prompt=enhanced_prompt,
            agent_type="coder",
            context="continuation"
        )
    
    async def _reinvoke_pe_for_review(self):
        """Re-invoke PE agent for periodic review"""
        logger.info("🔄 Re-invoking PE for periodic review")
        
        # Get latest Coder output - Note: This may need agent_id support
        # For now keeping session_id based naming as this is internal to polling manager
        coder_jsonl = self.comm_dir / f"coder_{self.session_id}.jsonl"
        
        review_prompt = f"""
Perform a periodic review of the Coder's implementation.

JSONL File: {coder_jsonl}

Please:
1. Review the latest changes and additions
2. Identify any new optimization opportunities
3. Check for performance issues
4. Provide constructive feedback

Focus on:
- Memory efficiency
- Computational performance
- Algorithm optimization
- Code quality
"""
        
        # Combine with original prompt if available
        enhanced_prompt = self.agent_prompt + "\n\n" + review_prompt if self.agent_prompt else review_prompt
        
        # Re-invoke PE
        await self._invoke_claude_agent(
            prompt=enhanced_prompt,
            agent_type="pe",
            context="periodic_review"
        )
    
    async def _invoke_claude_agent(self, prompt: str, agent_type: str, context: str):
        """Actually invoke Claude agent with the given prompt"""
        # Internal polling manager files - keeping session_id based naming
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_file = self.comm_dir / f"{agent_type}_{self.session_id}_{context}_{timestamp}.jsonl"
        
        # Build command
        cmd = [
            "claude",
            "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        # Add workspace directory
        if self.workspace_dir:
            cmd.extend(["--cwd", str(self.workspace_dir)])
        
        logger.info(f"🚀 Invoking {agent_type} agent for {context}")
        
        retry_count = 0
        while retry_count < self.max_retries:
            try:
                # Create subprocess
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=str(self.workspace_dir)
                )
                
                # Stream output to JSONL file
                with open(output_file, 'w') as f:
                    line_count = 0
                    async for line in process.stdout:
                        if line:
                            line_str = line.decode('utf-8').strip()
                            f.write(line_str + '\n')
                            f.flush()
                            line_count += 1
                            
                            # Parse and log key events
                            try:
                                data = json.loads(line_str)
                                if data.get('type') == 'tool_use':
                                    tool_name = data.get('name', 'unknown')
                                    logger.info(f"🔧 {agent_type} using tool: {tool_name}")
                                elif data.get('type') == 'completion':
                                    logger.info(f"✅ {agent_type} completed {context}")
                                    
                                    # Check for completion signals
                                    if agent_type == "coder" and "TASK_COMPLETE" in str(data.get('result', '')):
                                        self._signal_completion("coder_complete")
                                    elif agent_type == "pe" and data.get('feedback_type') == 'approved':
                                        self._signal_completion("pe_approved")
                                        
                            except json.JSONDecodeError:
                                pass
                
                # Wait for completion
                await process.wait()
                
                if process.returncode == 0:
                    logger.info(f"✅ {agent_type} invocation successful for {context}")
                    break
                else:
                    raise Exception(f"Process exited with code {process.returncode}")
                    
            except Exception as e:
                retry_count += 1
                logger.error(f"❌ {agent_type} invocation failed (attempt {retry_count}): {e}")
                if retry_count < self.max_retries:
                    await asyncio.sleep(self.retry_delay)
                else:
                    logger.error(f"Max retries reached for {agent_type} invocation")
                    raise
    
    async def _read_agent_state(self, agent_type: str) -> Dict:
        """Read current agent state from JSONL files"""
        state = {
            "files_created": 0,
            "last_action": "Unknown",
            "tools_used": []
        }
        
        # Find latest JSONL file for agent - internal polling manager pattern
        pattern = f"{agent_type}_{self.session_id}*.jsonl"
        jsonl_files = list(self.comm_dir.glob(pattern))
        
        if jsonl_files:
            # Sort by modification time and get latest
            latest_file = max(jsonl_files, key=lambda f: f.stat().st_mtime)
            
            try:
                with open(latest_file, 'r') as f:
                    for line in f:
                        try:
                            data = json.loads(line.strip())
                            if data.get('type') == 'tool_use':
                                tool_name = data.get('name', 'unknown')
                                state['tools_used'].append(tool_name)
                                state['last_action'] = f"Used tool: {tool_name}"
                                
                                if tool_name == 'write_to_file':
                                    state['files_created'] += 1
                                    
                        except json.JSONDecodeError:
                            pass
            except Exception as e:
                logger.error(f"Error reading agent state: {e}")
        
        return state
    
    def _signal_completion(self, flag: str):
        """Signal completion to Redis"""
        self.redis.set(flag, "true", ex=3600)  # Expire after 1 hour
        logger.info(f"✅ Signaled {flag}")
    
    def _set_state(self, state: AgentState):
        """Update agent state in Redis"""
        state_data = {
            "status": state.value,
            "agent_id": self.agent_id,
            "updated_at": time.time()
        }
        
        if self.current_task:
            state_data["current_task_id"] = self.current_task.get("id")
            
        self.redis.hset(self.state_key, mapping={
            k: str(v) for k, v in state_data.items()
        })
    
    def _mark_task_processed(self, task_id: str):
        """Mark task as processed in Redis"""
        processed_key = f"processed_tasks:{self.agent_id}"
        self.redis.hset(processed_key, task_id, json.dumps({
            "processed_at": time.time(),
            "agent_id": self.agent_id
        }))
    
    def stop_polling(self):
        """Stop the polling loop"""
        self.is_polling = False
        self._set_state(AgentState.IDLE)
        logger.info(f"🛑 {self.agent_id} stopped polling")


class EndOfTaskManager:
    """Manages end-of-task signaling and cleanup"""
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.coder_complete_key = "coder_task_complete"
        self.pe_approved_key = "pe_task_approved"
        self.task_queue = "ml_task_queue"
        
    def signal_coder_complete(self, session_id: str):
        """Signal that Coder has completed its task"""
        self.redis.set(self.coder_complete_key, "true")
        logger.info(f"✅ Coder signaled completion for session {session_id}")
        
        # Remove pending recurring tasks for Coder
        self._remove_recurring_tasks("coder")
        
        # Check for pending PE feedback tasks
        if self._check_pending_feedback_tasks():
            logger.info("📨 Pending PE feedback found, resetting completion flag")
            self.redis.set(self.coder_complete_key, "false")
    
    def signal_pe_approved(self, session_id: str):
        """Signal that PE has approved the work"""
        self.redis.set(self.pe_approved_key, "true")
        logger.info(f"✅ PE approved work for session {session_id}")
        
        # Remove pending recurring tasks for PE
        self._remove_recurring_tasks("pe")
    
    def _remove_recurring_tasks(self, agent_type: str):
        """Remove recurring tasks for specified agent from queue"""
        queue_length = self.redis.llen(self.task_queue)
        removed_count = 0
        
        for i in range(queue_length - 1, -1, -1):  # Iterate backwards
            task_json = self.redis.lindex(self.task_queue, i)
            if not task_json:
                continue
                
            try:
                task = json.loads(task_json)
                
                # Check if it's a recurring task for this agent
                if (task.get("target_agent") == agent_type and 
                    task.get("priority") == 2 and  # Low priority (recurring)
                    task.get("data", {}).get("recurring")):
                    
                    # Remove the task
                    self.redis.lrem(self.task_queue, 1, task_json)
                    removed_count += 1
                    
            except json.JSONDecodeError:
                continue
        
        if removed_count > 0:
            logger.info(f"🗑️ Removed {removed_count} recurring tasks for {agent_type}")
    
    def _check_pending_feedback_tasks(self) -> bool:
        """Check if there are pending PE feedback tasks"""
        queue_length = self.redis.llen(self.task_queue)
        
        for i in range(queue_length):
            task_json = self.redis.lindex(self.task_queue, i)
            if not task_json:
                continue
                
            try:
                task = json.loads(task_json)
                if task.get("type") in ["pe_feedback", "feedback_response"]:
                    return True
            except json.JSONDecodeError:
                continue
                
        return False
    
    def check_workflow_complete(self) -> bool:
        """Check if workflow is complete (both agents done, no pending feedback)"""
        coder_complete = self.redis.get(self.coder_complete_key) == b"true"
        pe_approved = self.redis.get(self.pe_approved_key) == b"true"
        
        if coder_complete and pe_approved:
            # Double-check for pending feedback
            if not self._check_pending_feedback_tasks():
                logger.info("✅ Workflow complete: Both agents done, no pending feedback")
                return True
            else:
                logger.info("⏳ Both agents done but pending feedback exists")
                # Reset coder completion flag to process the feedback
                self.redis.set(self.coder_complete_key, "false")
                
        return False
    
    def reset_completion_flags(self):
        """Reset all completion flags"""
        self.redis.set(self.coder_complete_key, "false")
        self.redis.set(self.pe_approved_key, "false")
        logger.info("🔄 Reset all completion flags")


class PriorityTaskScheduler:
    """Schedules tasks with priority handling"""
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.task_queue = "ml_task_queue"
        
    def schedule_task(self, task: Dict, priority: TaskPriority = TaskPriority.LOW):
        """Schedule a task with specified priority"""
        task["priority"] = priority.value
        task["created_at"] = time.time()
        
        if "id" not in task:
            task["id"] = f"task_{int(time.time() * 1000)}"
        
        # Add to queue
        task_json = json.dumps(task)
        
        if priority == TaskPriority.HIGH:
            # Add high priority tasks to front of queue
            self.redis.lpush(self.task_queue, task_json)
            logger.info(f"📌 Scheduled HIGH priority task: {task.get('type')}")
        else:
            # Add low priority tasks to back of queue
            self.redis.rpush(self.task_queue, task_json)
            logger.info(f"📋 Scheduled LOW priority task: {task.get('type')}")
        
        return task["id"]
    
    def schedule_pe_feedback(self, coder_id: str, feedback: str, session_id: str):
        """Schedule PE feedback task (high priority)"""
        task = {
            "type": "pe_feedback",
            "target_agent": "coder",
            "data": {
                "feedback": feedback,
                "from_pe": True,
                "session_id": session_id,
                "coder_id": coder_id
            }
        }
        
        return self.schedule_task(task, TaskPriority.HIGH)
    
    def schedule_recurring_review(self, session_id: str, workspace: str, jsonl_path: str):
        """Schedule recurring PE review (low priority)"""
        task = {
            "type": "recurring_review",
            "target_agent": "pe",
            "data": {
                "session_id": session_id,
                "workspace": workspace,
                "jsonl_path": jsonl_path,
                "recurring": True
            }
        }
        
        return self.schedule_task(task, TaskPriority.LOW)
    
    def schedule_continue_work(self, session_id: str, workspace: str):
        """Schedule Coder continuation (low priority)"""
        task = {
            "type": "continue_work",
            "target_agent": "coder",
            "data": {
                "session_id": session_id,
                "workspace": workspace,
                "recurring": True,
                "instruction": "Continue working on the implementation"
            }
        }
        
        return self.schedule_task(task, TaskPriority.LOW)


# Example usage
async def main():
    """Example usage of the polling system"""
    # Initialize Redis
    redis_client = redis.Redis(host='localhost', port=6379, db=15, decode_responses=False)
    
    # Create managers
    coder_polling = TaskPollingManager(redis_client, "coder_001", "coder")
    pe_polling = TaskPollingManager(redis_client, "pe_001", "pe")
    end_task_mgr = EndOfTaskManager(redis_client)
    scheduler = PriorityTaskScheduler(redis_client)
    
    # Reset flags
    end_task_mgr.reset_completion_flags()
    
    # Schedule some initial tasks
    scheduler.schedule_recurring_review("session_001", "/workspace", "/logs/session.jsonl")
    scheduler.schedule_continue_work("session_001", "/workspace")
    
    # Start polling in parallel
    try:
        await asyncio.gather(
            coder_polling.start_polling(),
            pe_polling.start_polling()
        )
    except KeyboardInterrupt:
        logger.info("Stopping polling...")
        coder_polling.stop_polling()
        pe_polling.stop_polling()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())