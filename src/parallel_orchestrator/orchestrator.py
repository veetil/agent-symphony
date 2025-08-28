#!/usr/bin/env python3
"""
orchestrator.py - Main MLParallelAgentOrchestrator class
Extracted from parallel_agents_ml.py lines 102-599, 1114-1377 (excluding agent runner methods)
"""

import os
import sys
import json
import time
import asyncio
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional, List
from concurrent.futures import ThreadPoolExecutor

# Import from core
from core.redis_utils import RedisClient, HookTaskQueue
from core.task_polling_manager import TaskPollingManager, TaskPriority, AgentState
from core.termination_controller import TerminationController

# Import polling wrappers
from polling.agent_polling_wrapper import PEAgentPollingWrapper, CoderAgentPollingWrapper
from polling.polling_config import PollingConfig

# Import from local modules
from .config_loader import load_configs, get_default_polling_config
from .hook_manager import create_coder_hook_script, create_pe_hook_script, create_claude_settings
from .agent_runners import run_coder_agent, run_pe_agent, run_coder_agent_with_polling, run_pe_agent_with_polling, run_pe_agent_with_enforcement, run_coder_agent_with_enforcement
from .stage1_monitor import monitor_pe_feedback_stage1  # Keep for backward compatibility
from .pe_monitor import monitor_pe_with_persistence  # New enhanced PE monitor
from .coder_monitor import CoderMonitor

logger = logging.getLogger(__name__)


class MLParallelAgentOrchestrator:
    """
    ML-focused orchestrator for parallel agent execution.
    From lines 102-1377 of original file.
    
    This class manages:
    - Loading prompts and configuration from separate YAML files
    - Parallel execution of Coder and PE agents for ML tasks
    - Enhanced feedback injection for optimization opportunities
    
    Key Design Decisions:
    - Uses YAML configs for flexibility and experimentation
    - Implements direct Redis LPUSH instead of HookTaskQueue
    - Creates comprehensive logging for debugging
    - Validates JSON feedback with strict schema
    """
    
    def __init__(self, coder_config: str = "coder_agent_config.yaml",
                 pe_config: str = "pe_agent_config.yaml",
                 workspace_dir: str = None, verbose: bool = True,
                 enforce_json: bool = False, no_compact: bool = False,
                 compact_threshold: int = 600000, 
                 compact_max_value: int = 2000,
                 compact_preserve_lines: int = 50):
        """
        Initialize the ML parallel agent orchestrator.
        From lines 118-219 of original file.
        
        Args:
            coder_config: Path to Coder agent YAML configuration file
            pe_config: Path to PE agent YAML configuration file
            workspace_dir: Optional workspace directory
            verbose: Enable verbose logging
            
        Configuration Files:
        - coder_config: Contains agent name, prompt, task description
        - pe_config: Contains agent name, prompt, review process
        Both files allow easy customization without code changes
        """
        # Load configurations
        base_path = Path(__file__).parent.parent.parent / "examples_module_based"
        self.coder_config, self.pe_config, self.coder_config_path, self.pe_config_path = \
            load_configs(coder_config, pe_config, base_path)
        
        # Create unique workspace if not provided
        # Uses timestamp to avoid conflicts between runs
        if workspace_dir:
            self.workspace = Path(workspace_dir)
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.workspace = Path(f"/tmp/agent_symphony_{timestamp}")
        
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.verbose = verbose
        self.enforce_json = enforce_json
        self.no_compact = no_compact
        self.compact_threshold = compact_threshold
        self.compact_max_value = compact_max_value
        self.compact_preserve_lines = compact_preserve_lines
        
        # Setup automatic character-based compaction
        self.enable_compaction = not no_compact
        
        if self.enable_compaction:
            logger.info(f"✅ Automatic JSONL compaction enabled ({compact_threshold:,} character threshold, {compact_max_value:,} char max value, preserve {compact_preserve_lines} lines)")
        else:
            logger.info("🚫 Automatic JSONL compaction disabled (--no-compact flag set)")
        
        self.claude_command = 'claude'  # Keep default for compatibility
        
        self.dangerously_skip_permissions = True
        self.env = None  # Will be set if needed
        
        # Communication directory for JSONL streams
        # Both agents write their output here for analysis
        self.comm_dir = self.workspace / "communication"
        self.comm_dir.mkdir(exist_ok=True)
        
        # Hooks directory for Claude's PreToolUse hook
        # Must be in .claude/hooks/ for Claude to recognize it
        self.hooks_dir = self.workspace / ".claude" / "hooks"
        self.hooks_dir.mkdir(parents=True, exist_ok=True)
        
        logger.info(f"🚀 Initializing ML Parallel Agent Orchestrator")
        logger.info(f"📁 Workspace: {self.workspace}")
        
        # Initialize Redis components (for hook queue)
        # CRITICAL: RedisClient defaults to DB 15, not DB 0!
        # This was a major bug - hook script must use same DB
        self.redis_client = RedisClient()  # Uses DB 15 by default
        self.hook_queue = HookTaskQueue(self.redis_client.client)
        
        # Log Redis connection details - CRITICAL for debugging
        # These EXACT values must be used in the hook script
        redis_db = self.redis_client.connection.db  # Will be 15
        redis_host = self.redis_client.connection.host
        redis_port = self.redis_client.connection.port
        logger.info(f"📡 Redis connection: {redis_host}:{redis_port} DB={redis_db}")
        
        # Thread pool with 2 workers for parallel execution
        self.executor = ThreadPoolExecutor(max_workers=2)
        
        # Track feedback opportunities for reporting
        self.feedback_count = 0
        self.optimization_suggestions = []
        
        # Polling infrastructure
        self.coder_polling: Optional[TaskPollingManager] = None
        self.pe_polling: Optional[TaskPollingManager] = None
        self.polling_tasks: List[asyncio.Task] = []
        self.polling_enabled: bool = False
        
        # Configuration (from YAML or defaults)
        self.polling_config = get_default_polling_config()
        
        # Polling wrappers (initialized when polling is enabled)
        self.coder_wrapper: Optional[CoderAgentPollingWrapper] = None
        self.pe_wrapper: Optional[PEAgentPollingWrapper] = None
        
        # Initialize termination controller
        self.termination_controller = None
        self._init_termination_controller()
        
        logger.info("✅ ML Orchestrator initialized successfully")
    
    def _init_termination_controller(self):
        """Initialize the termination controller with Redis client."""
        try:
            self.termination_controller = TerminationController(
                redis_client=self.redis_client.client,
                logger=logger
            )
            logger.info("✅ Termination controller initialized")
        except Exception as e:
            logger.error(f"❌ Failed to initialize termination controller: {e}")
            # Set to None if initialization fails - non-critical component
            self.termination_controller = None
    
    def setup_workspace(self) -> bool:
        """
        Set up the workspace with ML task description from config.
        From lines 221-262 of original file.
        
        Creates:
        - task.md: Task description for Coder agent
        - performance_targets.json: Performance goals for reference
        
        Returns:
            True if setup successful
            
        Note: The task.md file is what the Coder agent reads first
        """
        logger.info("📁 Setting up ML workspace...")
        
        # Create task file from configuration
        # The Coder agent will read this to understand what to build
        task_file = self.workspace / "task.md"
        task_content = self.coder_config['task']['description']
        task_file.write_text(task_content)
        logger.info(f"✅ Created ML task description: {task_file}")
        
        # Create a performance tracking file
        # This provides concrete targets for optimization
        perf_file = self.workspace / "performance_targets.json"
        perf_targets = {
            "forward_pass_ms": 1.0,
            "backward_pass_ms": 3.0,
            "memory_usage_mb": 50,
            "throughput_samples_per_sec": 10000,
            "optimization_goals": [
                "Vectorize all operations",
                "Minimize memory allocations",
                "Use in-place operations",
                "Cache-friendly access patterns",
                "Efficient gradient accumulation"
            ]
        }
        perf_file.write_text(json.dumps(perf_targets, indent=2))
        logger.info(f"✅ Created performance targets: {perf_file}")
        
        return True
    
    def setup_polling_managers(self, session_id: str = None) -> None:
        """
        Initialize polling managers for both agents with proper configuration.
        From lines 466-504 of original file.
        
        Args:
            session_id: Unique session identifier (auto-generated if not provided)
            
        Raises:
            RuntimeError: If Redis connection fails
        """
        if not session_id:
            session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        try:
            # Initialize Coder polling manager with agent_id from config (fallback to session_id)
            coder_agent_id = self.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
            self.coder_polling = TaskPollingManager(
                redis_client=self.redis_client.client,
                agent_id=coder_agent_id,
                agent_type="coder"
            )
            
            # Initialize PE polling manager with agent_id from config (fallback to session_id)
            pe_agent_id = self.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
            self.pe_polling = TaskPollingManager(
                redis_client=self.redis_client.client,
                agent_id=pe_agent_id,
                agent_type="pe"
            )
            
            # Apply configuration
            for manager in [self.coder_polling, self.pe_polling]:
                manager.polling_interval = self.polling_config['interval']
                manager.max_retries = self.polling_config['max_retries']
                manager.retry_delay = self.polling_config['retry_delay']
            
            logger.info(f"✅ Polling managers initialized for session {session_id}")
            
        except Exception as e:
            logger.error(f"Failed to setup polling managers: {e}")
            raise RuntimeError(f"Polling manager setup failed: {e}")
    
    def setup_polling_wrappers(self, session_id: str = None) -> None:
        """
        Initialize polling wrappers for both agents.
        
        Args:
            session_id: Unique session identifier (auto-generated if not provided)
        """
        if not session_id:
            session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Create PollingConfig from orchestrator's polling config
        polling_config = PollingConfig(
            interval=self.polling_config.get('interval', 3),
            log_frequency=self.polling_config.get('log_frequency', 10),
            max_polls=self.polling_config.get('max_polls', 1200),
            redis_db=15,  # Match the RedisClient default
            workspace=str(self.workspace),
            verbose=self.verbose,
            session_timeout=self.polling_config.get('timeout', 3600),
            compact_threshold=self.compact_threshold,
            compact_max_value=self.compact_max_value,
            compact_preserve_lines=self.compact_preserve_lines
        )
        
        # Initialize wrappers
        self.coder_wrapper = CoderAgentPollingWrapper(config=polling_config)
        self.pe_wrapper = PEAgentPollingWrapper(config=polling_config)
        
        logger.info(f"✅ Polling wrappers initialized for session {session_id}")
    
    async def start_polling(self) -> None:
        """
        Start asynchronous polling for both agents.
        From lines 506-535 of original file.
        
        Creates separate async tasks for each agent's polling loop.
        Tasks are tracked for proper lifecycle management.
        """
        if not self.polling_enabled:
            logger.info("Polling disabled - skipping start_polling")
            return
        
        if not self.coder_polling or not self.pe_polling:
            raise RuntimeError("Polling managers not initialized")
        
        try:
            # Create polling tasks with error handling
            self.polling_tasks = [
                asyncio.create_task(
                    self._run_polling_with_recovery(self.coder_polling, "coder")
                ),
                asyncio.create_task(
                    self._run_polling_with_recovery(self.pe_polling, "pe")
                )
            ]
            
            logger.info("🚀 Started polling for both agents")
            
        except Exception as e:
            logger.error(f"Failed to start polling: {e}")
            raise
    
    async def _run_polling_with_recovery(self, manager: TaskPollingManager,
                                         agent_type: str) -> None:
        """
        Run polling with automatic recovery on failure.
        From lines 537-561 of original file.
        
        Args:
            manager: The polling manager instance
            agent_type: Type of agent (coder/pe)
        """
        retry_count = 0
        while retry_count < self.polling_config['max_retries']:
            try:
                await manager.start_polling()
                break  # Normal exit
            except asyncio.CancelledError:
                logger.info(f"Polling cancelled for {agent_type}")
                break
            except Exception as e:
                retry_count += 1
                logger.error(f"Polling error for {agent_type}: {e} (retry {retry_count})")
                if retry_count < self.polling_config['max_retries']:
                    await asyncio.sleep(self.polling_config['retry_delay'])
                else:
                    logger.error(f"Max retries reached for {agent_type} polling")
                    raise
    
    async def stop_polling(self) -> None:
        """
        Gracefully stop all polling tasks with proper cleanup.
        From lines 563-599 of original file.
        
        Ensures all tasks are cancelled and resources are released.
        """
        if not self.polling_enabled:
            return
        
        logger.info("Stopping polling tasks...")
        
        # Signal managers to stop
        if self.coder_polling:
            self.coder_polling.is_polling = False
        if self.pe_polling:
            self.pe_polling.is_polling = False
        
        # Cancel all tasks with timeout
        if self.polling_tasks:
            # Give tasks time to complete current operations
            await asyncio.sleep(0.5)
            
            for task in self.polling_tasks:
                if not task.done():
                    task.cancel()
            
            # Wait for cancellation with timeout
            try:
                await asyncio.wait_for(
                    asyncio.gather(*self.polling_tasks, return_exceptions=True),
                    timeout=5.0
                )
            except asyncio.TimeoutError:
                logger.warning("Some polling tasks did not stop cleanly")
        
        self.polling_tasks = []
        logger.info("🛑 All polling tasks stopped")
    
    async def run_parallel_agents(self, enable_polling: bool = False,
                                  polling_config: Dict[str, Any] = None,
                                  enable_monitor: bool = False,
                                  enable_stage2: bool = False,
                                  enable_coder_monitor: bool = False) -> Dict[str, Any]:
        """
        Run both agents in parallel with optional polling support.
        From lines 1114-1216 of original file.
        
        Args:
            enable_polling: Enable continuous task polling
            polling_config: Optional polling configuration overrides
            enable_monitor: Enable Stage 1 continuous feedback monitor
            enable_stage2: Enable Stage 2 Redis task creation for hook injection
            enable_coder_monitor: Enable Coder output monitor for PE review tasks
            
        Returns:
            Execution results with metrics and artifacts
        """
        # Apply configuration
        self.polling_enabled = enable_polling
        if polling_config:
            self.polling_config.update(polling_config)
        
        session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        start_time = time.time()
        
        # Initialize polling if enabled
        if self.polling_enabled:
            self.setup_polling_managers(session_id)
            await self.start_polling()
        
        # Track monitor tasks
        monitor_task = None
        coder_monitor = None
        coder_monitor_task = None
        
        try:
            logger.info(f"🚀 Starting parallel ML agents (session: {session_id})")
            logger.info(f"🎯 Task: {self.coder_config['task']['title']}")
            logger.info(f"📊 Polling enabled: {self.polling_enabled}")
            logger.info(f"📡 Monitor enabled: {enable_monitor}")
            if enable_stage2:
                logger.info(f"🚀 Stage 2 enabled: Redis task creation active")
            
            # Launch Stage 1/2 monitor if enabled
            if enable_monitor:
                stage_label = "Stage 2" if enable_stage2 else "Stage 1"
                # Use enhanced PE monitor with self-scheduling persistence
                monitor_task = asyncio.create_task(
                    monitor_pe_with_persistence(self, session_id, enable_stage2)
                )
                logger.info(f"✅ {stage_label} PE monitor launched with self-scheduling persistence")
                logger.info(f"📌 PE monitor will auto-schedule LOW priority continuations")
            
            # Launch Coder monitor if enabled
            if enable_coder_monitor:
                coder_monitor = CoderMonitor(self)
                coder_monitor_task = asyncio.create_task(
                    coder_monitor.monitor_coder_output(session_id, enable_stage2=enable_stage2)
                )
                stage_label = "Stage 2" if enable_stage2 else "Stage 1"
                logger.info(f"✅ Coder output monitor ({stage_label}) launched in background")
            
            # Setup workspace
            if not self.setup_workspace():
                raise RuntimeError("Workspace setup failed")
            
            # Create hook infrastructure with agent-specific hooks
            coder_hook = create_coder_hook_script(self.workspace, self.redis_client)
            pe_hook = create_pe_hook_script(self.workspace, self.redis_client)
            create_claude_settings(self.workspace, [coder_hook, pe_hook])
            
            # Get agent_id for consistent JSONL filenames
            coder_agent_id = self.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
            
            # Execute agents in parallel
            loop = asyncio.get_event_loop()
            with self.executor:
                if self.polling_enabled:
                    # Setup polling wrappers
                    self.setup_polling_wrappers(session_id)
                    
                    # Launch Coder agent - prioritize polling when enabled
                    # If both polling and enforcement are enabled, use polling with enforcement flag
                    coder_future = loop.run_in_executor(
                        self.executor,
                        asyncio.run,
                        run_coder_agent_with_polling(self, session_id, enforce_json=self.enforce_json)
                    )
                    
                    # Staggered PE agent start
                    await asyncio.sleep(self.polling_config.get('pe_delay', 3))
                    
                    # ALWAYS use polling version - enforcement is handled inside
                    pe_future = loop.run_in_executor(
                        self.executor,
                        asyncio.run,
                        run_pe_agent_with_polling(
                            self,
                            session_id,
                            str(self.comm_dir / f"{coder_agent_id}.jsonl")
                        )
                    )
                else:
                    # Use regular execution without polling
                    if self.enforce_json:
                        coder_future = loop.run_in_executor(
                            self.executor,
                            asyncio.run,
                            run_coder_agent_with_enforcement(self, session_id)
                        )
                    else:
                        coder_future = loop.run_in_executor(
                            self.executor,
                            asyncio.run,
                            run_coder_agent(self, session_id)
                        )
                    
                    # Staggered PE agent start
                    await asyncio.sleep(self.polling_config.get('pe_delay', 3))
                    
                    # Use enforcement version if flag is set  
                    # NOTE: This non-polling path is for historic reasons only
                    # Polling should be the default
                    if self.enforce_json:
                        pe_future = loop.run_in_executor(
                            self.executor,
                            asyncio.run,
                            run_pe_agent_with_enforcement(
                                self,
                                session_id,
                                str(self.comm_dir / f"{coder_agent_id}.jsonl")
                            )
                        )
                    else:
                        pe_future = loop.run_in_executor(
                            self.executor,
                            asyncio.run,
                            run_pe_agent(
                                self,
                                session_id,
                                str(self.comm_dir / f"{coder_agent_id}.jsonl")
                            )
                        )
                
                # Monitor for termination conditions while agents run
                termination_check_interval = 5  # Check every 5 seconds
                max_runtime = self.polling_config['timeout']
                elapsed_time = 0
                coder_result = None
                
                logger.info("Starting termination monitoring loop...")
                
                while elapsed_time < max_runtime:
                    # Check if agents are still running
                    if coder_future.done() and pe_future.done():
                        logger.info("Both agents have completed")
                        coder_result = await coder_future
                        await pe_future
                        break
                    
                    # Check termination conditions if controller is available
                    if self.termination_controller:
                        # Sync state from Redis
                        self.termination_controller.sync_from_redis()
                        
                        # Check termination
                        should_terminate, reason = self.termination_controller.check_termination()
                        
                        if should_terminate:
                            logger.info(f"🛑 TERMINATION TRIGGERED: {reason}")
                            logger.info("Stopping polling wrappers and cancelling agent futures...")
                            
                            # Stop polling wrappers first
                            if self.polling_enabled:
                                if self.coder_wrapper:
                                    logger.info("Stopping Coder polling wrapper...")
                                    self.coder_wrapper.stop()
                                
                                if self.pe_wrapper:
                                    logger.info("Stopping PE polling wrapper...")
                                    self.pe_wrapper.stop()
                            
                            # Cancel the agent futures
                            if not coder_future.done():
                                coder_future.cancel()
                                logger.info("Cancelled Coder agent future")
                            
                            if not pe_future.done():
                                pe_future.cancel()
                                logger.info("Cancelled PE agent future")
                            
                            # Broadcast termination
                            self.termination_controller.broadcast_termination(
                                reason=reason
                            )
                            
                            logger.info("✅ Workflow terminated successfully")
                            break
                    
                    # Wait before next check
                    await asyncio.sleep(termination_check_interval)
                    elapsed_time += termination_check_interval
                    
                    if elapsed_time % 30 == 0:  # Log status every 30 seconds
                        logger.info(f"Workflow running for {elapsed_time}s, checking termination conditions...")
                
                # Handle timeout
                if elapsed_time >= max_runtime:
                    logger.error(f"Workflow timeout after {max_runtime}s")
                    
                    # Stop polling wrappers on timeout
                    if self.polling_enabled:
                        if self.coder_wrapper:
                            self.coder_wrapper.stop()
                        if self.pe_wrapper:
                            self.pe_wrapper.stop()
                    
                    if not coder_future.done():
                        coder_future.cancel()
                    if not pe_future.done():
                        pe_future.cancel()
                    raise asyncio.TimeoutError(f"Workflow exceeded maximum runtime of {max_runtime}s")
            
            # Collect results
            artifacts = self.collect_artifacts()
            self.generate_optimization_report()
            
            return {
                "session_id": session_id,
                "coder_result": coder_result,
                "artifacts": artifacts,
                "feedback_count": self.feedback_count,
                "optimization_suggestions": self.optimization_suggestions,
                "polling_enabled": self.polling_enabled,
                "execution_time": time.time() - start_time,
                "metrics": {
                    "workspace": str(self.workspace),
                    "feedback_injected": self.feedback_count,
                    "optimizations_found": len(self.optimization_suggestions),
                    "polling_active": self.polling_enabled
                }
            }
            
        except asyncio.TimeoutError:
            logger.error(f"Workflow timeout after {self.polling_config['timeout']}s")
            raise
            
        except Exception as e:
            logger.error(f"Workflow failed: {e}")
            raise
            
        finally:
            # Ensure cleanup
            if self.polling_enabled:
                await self.stop_polling()
            
            # Cancel PE monitor if running
            if monitor_task and not monitor_task.done():
                logger.info("Cancelling PE monitor...")
                monitor_task.cancel()
                try:
                    await monitor_task
                except asyncio.CancelledError:
                    pass
            
            # Cancel Coder monitor if running
            if coder_monitor_task:
                if coder_monitor and coder_monitor.should_terminate:
                    logger.info("Coder monitor terminated due to PE approval")
                elif not coder_monitor_task.done():
                    logger.info("Cancelling Coder monitor...")
                    coder_monitor_task.cancel()
                    try:
                        await coder_monitor_task
                    except asyncio.CancelledError:
                        pass
            
            await self.cleanup()
    
    async def run_parallel_agents_legacy(self) -> Dict[str, Any]:
        """
        Legacy method for backward compatibility - runs without polling.
        From lines 1218-1288 of original file.
        
        Workflow:
        1. Setup workspace with task files
        2. Create hook script and settings
        3. Start Coder agent
        4. Wait briefly, then start PE agent
        5. Collect results and generate report
        
        Returns:
            Execution results with optimization metrics
        """
        logger.info("🚀 Starting ML parallel agent execution (legacy mode)...")
        logger.info(f"🎯 Task: {self.coder_config['task']['title']}")
        
        # Setup workspace
        if not self.setup_workspace():
            return {"error": "Failed to setup workspace", "success": False}
        
        # Create hook scripts and settings with agent-specific filtering
        coder_hook = create_coder_hook_script(self.workspace, self.redis_client)
        pe_hook = create_pe_hook_script(self.workspace, self.redis_client)
        create_claude_settings(self.workspace, [coder_hook, pe_hook])
        
        # Generate session ID
        session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        try:
            # Start Coder agent
            logger.info("📝 Starting ML Coder agent...")
            if self.enforce_json:
                coder_task = asyncio.create_task(run_coder_agent_with_enforcement(self, session_id))
            else:
                coder_task = asyncio.create_task(run_coder_agent(self, session_id))
            
            # Wait for Coder to start generating output
            # This delay is important to ensure Coder has something for PE to review
            delay = self.coder_config.get('configuration', {}).get('feedback_delay_seconds', 3)
            await asyncio.sleep(delay)
            
            # Start PE agent to review Coder's work
            coder_agent_id = self.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
            coder_jsonl_path = self.comm_dir / f"{coder_agent_id}.jsonl"
            logger.info("📝 Starting PE agent for optimization review...")
            # Always use regular version - enforcement should be integrated into polling
            # TODO: Add enforcement support to regular run_pe_agent if needed
            pe_task = asyncio.create_task(run_pe_agent(self, session_id, str(coder_jsonl_path)))
            
            # Wait for both agents to complete
            logger.info("⏳ Waiting for agents to complete ML implementation...")
            coder_result = await coder_task
            await pe_task
            
            logger.info("✅ Both agents completed")
            
            # Collect results
            results = {
                "success": True,
                "session_id": session_id,
                "workspace": str(self.workspace),
                "coder_result": coder_result,
                "feedback_count": self.feedback_count,
                "optimization_suggestions": self.optimization_suggestions,
                "artifacts": self.collect_artifacts()
            }
            
            # Generate optimization report
            self.generate_optimization_report()
            
            return results
            
        except Exception as e:
            logger.error(f"❌ Parallel execution failed: {e}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return {"error": str(e), "success": False}
    
    def collect_artifacts(self) -> Dict[str, Any]:
        """
        Collect created artifacts from ML workspace.
        From lines 1290-1331 of original file.
        
        Categorizes files by type:
        - Python implementation files
        - Test files
        - Performance/benchmark files
        - JSONL communication files
        
        Returns:
            Dictionary of artifacts including ML files
        """
        artifacts = {
            "python_files": [],
            "jsonl_files": [],
            "performance_files": [],
            "test_files": []
        }
        
        # Collect Python files
        for py_file in self.workspace.glob("*.py"):
            file_name = py_file.name
            artifacts["python_files"].append(file_name)
            
            # Categorize files
            if "test" in file_name.lower():
                artifacts["test_files"].append(file_name)
            elif "benchmark" in file_name.lower() or "perf" in file_name.lower():
                artifacts["performance_files"].append(file_name)
        
        # Collect JSONL files
        for jsonl_file in self.comm_dir.glob("*.jsonl"):
            artifacts["jsonl_files"].append(str(jsonl_file.name))
        
        # Check for performance reports
        for report_file in self.workspace.glob("*.md"):
            if "profil" in report_file.name.lower() or "perf" in report_file.name.lower():
                artifacts["performance_files"].append(report_file.name)
        
        logger.info(f"📦 Collected ML artifacts: {artifacts}")
        return artifacts
    
    def generate_optimization_report(self) -> None:
        """Generate a summary report of optimization feedback.
        From lines 1333-1371 of original file."""
        report_path = self.workspace / "optimization_report.md"
        
        report_content = f"""# ML Optimization Report

## Session Summary
- **Date**: {datetime.now().isoformat()}
- **Project**: Neural Network Optimization
- **Total Feedback Items**: {self.feedback_count}

## Optimization Feedback Timeline

"""
        
        for i, suggestion in enumerate(self.optimization_suggestions, 1):
            report_content += f"""### Feedback #{i}
- **Time**: {suggestion.get('timestamp', 'N/A')}
- **Category**: {suggestion.get('category', 'general')}
- **Priority**: {suggestion.get('priority', 'normal')}

"""
        
        # Add feedback statistics if available
        stats_file = self.workspace / "feedback_stats.json"
        if stats_file.exists():
            with open(stats_file, 'r') as f:
                stats = json.load(f)
            
            report_content += f"""## Feedback Statistics
- **Total Feedback**: {stats.get('total', 0)}
- **Critical Issues**: {stats.get('critical', 0)}
- **High Priority**: {stats.get('high', 0)}
- **Medium Priority**: {stats.get('medium', 0)}
- **Low Priority**: {stats.get('low', 0)}
"""
        
        report_path.write_text(report_content)
        logger.info(f"📊 Generated optimization report: {report_path}")
    
    async def cleanup(self):
        """Clean up resources.
        From lines 1373-1377 of original file."""
        logger.info("🧹 Cleaning up...")
        self.executor.shutdown(wait=True)
        logger.info("✅ Cleanup complete")