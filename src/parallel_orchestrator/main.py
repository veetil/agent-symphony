#!/usr/bin/env python3
"""
main.py - Entry point that imports and uses all modules
Extracted from parallel_agents_ml.py lines 1380-1476

This is the main entry point for the parallel agents system.
It demonstrates how the modular components work together.
"""

import os
import sys
import asyncio
import argparse
import logging
import redis

# Import the orchestrator
from parallel_orchestrator.orchestrator import MLParallelAgentOrchestrator
# Import Redis utilities for queue clearing
from core.redis_utils import RedisConnection, GlobalVariableManager

# Configure logging with timestamps and clear formatting
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def clear_redis_data(logger):
    """
    Clear ALL Redis data related to PE-Coder workflow.
    This includes queues, variables, termination flags, and all workflow state.
    
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        # Connect to Redis (using DB 15 as per the system default)
        conn = RedisConnection(host='localhost', port=6379, db=15)
        success, client = conn.connect()
        
        if not success:
            logger.error("Failed to connect to Redis for data clearing")
            return False
        
        logger.info("Connected to Redis for data clearing")
        
        cleared_count = 0
        
        # Clear specific queues
        queues_to_clear = [
            "pe_agent:tasks",
            "coder_agent:tasks",
            "queue:pe_agent:tasks",
            "queue:coder_agent:tasks",
            "coder_agent:feedback",
            "pe_agent:feedback"
        ]
        
        for queue in queues_to_clear:
            queue_len = client.llen(queue)
            if queue_len > 0:
                client.delete(queue)
                logger.info(f"  ✓ Cleared queue '{queue}' ({queue_len} items)")
                cleared_count += 1
            else:
                logger.debug(f"  - Queue '{queue}' was already empty")
        
        # Clear direct termination controller keys (not prefixed)
        termination_keys = [
            "CODER_TASK_COMPLETE",
            "PE_TERMINATION_SIGNAL",
            "PE_FEEDBACK_TYPE",
            "WORKFLOW_TERMINATED",
            "TERMINATION_REASON",
            "TERMINATION_TIMESTAMP",
            "WORKFLOW_STATUS"
        ]
        
        for key in termination_keys:
            if client.exists(key):
                client.delete(key)
                logger.info(f"  ✓ Cleared termination key '{key}'")
                cleared_count += 1
            else:
                logger.debug(f"  - Termination key '{key}' was not set")
        
        # Clear workflow termination signal
        workflow_keys = [
            "workflow:termination:signal",
            "workflow:termination:reason"
        ]
        
        for key in workflow_keys:
            if client.exists(key):
                client.delete(key)
                logger.info(f"  ✓ Cleared workflow key '{key}'")
                cleared_count += 1
        
        # Clear pe_coder:global:* prefixed keys (GlobalVariableManager keys)
        pe_global_keys = client.keys("pe_coder:global:*")
        if pe_global_keys:
            client.delete(*pe_global_keys)
            logger.info(f"  ✓ Cleared {len(pe_global_keys)} pe_coder:global:* keys")
            cleared_count += len(pe_global_keys)
        
        # Clear task metadata keys (task:* pattern)
        task_keys = client.keys("task:*")
        if task_keys:
            client.delete(*task_keys)
            logger.info(f"  ✓ Cleared {len(task_keys)} task metadata keys")
            cleared_count += len(task_keys)
        
        # Clear session keys (session:* pattern)
        session_keys = client.keys("session:*")
        if session_keys:
            client.delete(*session_keys)
            logger.info(f"  ✓ Cleared {len(session_keys)} session keys")
            cleared_count += len(session_keys)
        
        # Clear any remaining pe_coder:* prefixed keys
        pe_coder_keys = client.keys("pe_coder:*")
        if pe_coder_keys:
            client.delete(*pe_coder_keys)
            logger.info(f"  ✓ Cleared {len(pe_coder_keys)} pe_coder:* keys")
            cleared_count += len(pe_coder_keys)
        
        # Clear communication files pattern keys
        comm_keys = client.keys("communication:*")
        if comm_keys:
            client.delete(*comm_keys)
            logger.info(f"  ✓ Cleared {len(comm_keys)} communication:* keys")
            cleared_count += len(comm_keys)
        
        if cleared_count > 0:
            logger.info(f"Successfully cleared {cleared_count} Redis keys/data")
        else:
            logger.info("No Redis data needed clearing")
        
        return True
        
    except redis.ConnectionError as e:
        logger.error(f"Redis connection error during data clearing: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error during data clearing: {e}")
        return False


async def main():
    """
    Main entry point for the ML parallel agents system.
    From lines 1380-1471 of original file.
    
    Command-line arguments:
    - --coder-config: Path to Coder YAML config
    - --pe-config: Path to PE YAML config
    - --workspace: Optional workspace directory
    - --verbose: Enable verbose logging
    - --enable-polling: Enable continuous task polling
    - --polling-interval: Polling interval in seconds (default: 1.0)
    - --polling-timeout: Maximum execution time in seconds (default: 3600)
    - --clear-redis-queues: Clear all Redis queues before starting
    """
    # Check if we should clear Redis data (default behavior unless --keep-redis-data is specified)
    # This ensures clearing happens even if --help is also provided
    should_clear_redis = '--keep-redis-data' not in sys.argv
    if should_clear_redis:
        logger.info("="*80)
        logger.info("CLEARING REDIS DATA")
        logger.info("="*80)
        
        if clear_redis_data(logger):
            logger.info("Redis data cleared successfully")
            # If only clearing was requested (with help or as standalone), exit
            if '--help' in sys.argv or len(sys.argv) == 2:
                logger.info("Exiting after clearing Redis data")
                return
        else:
            logger.error("Failed to clear Redis data - continuing anyway")
        
        logger.info("")  # Empty line for readability
    
    parser = argparse.ArgumentParser(description='ML-Optimized Parallel Agent System')
    parser.add_argument('--coder-config', default='coder_agent_config.yaml',
                        help='Coder agent configuration file (default: coder_agent_config.yaml)')
    parser.add_argument('--pe-config', '--process-evaluation-config', 
                        default='pe_agent_config.yaml',
                        help='Process Evaluation agent configuration file (default: pe_agent_config.yaml)')
    parser.add_argument('--workspace', help='Workspace directory (optional)')
    parser.add_argument('--verbose', action='store_true', help='Enable verbose output')
    parser.add_argument('--disable-polling', action='store_true',
                        help='Disable continuous task polling from Redis (enabled by default)')
    parser.add_argument('--disable-monitor', action='store_true',
                        help='Disable Stage 1 continuous feedback monitor (enabled by default)')
    parser.add_argument('--stage2', action='store_true', default=True,
                        help='Enable Stage 2 Redis task creation (enabled by default)')
    parser.add_argument('--coder-monitor', action='store_true', default=True,
                        help='Enable Coder output monitor for PE review tasks (enabled by default)')
    parser.add_argument('--polling-interval', type=float, default=3.0,
                        help='Polling interval in seconds (default: 3.0)')
    parser.add_argument('--polling-timeout', type=int, default=3600,
                        help='Maximum execution time in seconds (default: 3600)')
    parser.add_argument('--polling-max-polls', type=int, default=1200,
                        help='Maximum number of polling attempts (default: 1200)')
    parser.add_argument('--polling-log-frequency', type=int, default=10,
                        help='Number of polls between status logs (default: 10)')
    parser.add_argument('--resume-coder-session', type=str, default=None,
                        help='Resume Coder agent from existing session ID')
    parser.add_argument('--resume-pe-session', type=str, default=None,
                        help='Resume PE agent from existing session ID')
    parser.add_argument('--keep-redis-data', action='store_true',
                        help='Keep existing Redis data (by default Redis is cleared before starting)')
    parser.add_argument('--clear-redis', action='store_true', default=True,
                        help='Clear ALL Redis data before starting (enabled by default)')
    parser.add_argument('--clear-redis-queues', action='store_true',
                        help='(Deprecated: use --clear-redis) Clear all Redis data before starting')
    parser.add_argument('--disable-json-enforcement', action='store_true',
                        help='Disable strict JSON enforcement with retry mechanism (enabled by default)')
    parser.add_argument('--no-compact', action='store_true',
                        help='Disable automatic JSONL compaction when resuming sessions (default: compact at 600k characters)')
    # Check environment variables for defaults
    compact_threshold_default = int(os.environ.get('AGENT_SYMPHONY_COMPACT_THRESHOLD', '600000'))
    compact_max_value_default = int(os.environ.get('AGENT_SYMPHONY_COMPACT_MAX_VALUE', '2000'))
    
    parser.add_argument('--compact-threshold', type=int, default=compact_threshold_default,
                        help=f'Character threshold for JSONL compaction (default: {compact_threshold_default}, env: AGENT_SYMPHONY_COMPACT_THRESHOLD)')
    parser.add_argument('--compact-max-value', type=int, default=compact_max_value_default,
                        help=f'Maximum character length for JSON values during compaction (default: {compact_max_value_default}, env: AGENT_SYMPHONY_COMPACT_MAX_VALUE)')
    parser.add_argument('--compact-preserve-lines', type=int, default=50,
                        help='Number of recent lines to preserve without compaction (default: 50)')
    
    args = parser.parse_args()
    
    logger.info("="*80)
    logger.info("ML PARALLEL AGENTS SYSTEM")
    logger.info("="*80)
    
    # Invert the defaults
    enable_polling = not args.disable_polling
    enable_monitor = not args.disable_monitor
    enforce_json = not args.disable_json_enforcement
    
    # Access arguments with hyphens using dot notation (argparse converts them to underscores)
    logger.info(f"Coder Configuration: {args.coder_config}")
    logger.info(f"PE Configuration: {args.pe_config}")
    logger.info(f"Polling Enabled: {enable_polling}")
    logger.info(f"PE Monitor Enabled: {enable_monitor}")
    logger.info(f"Coder Monitor Enabled: {args.coder_monitor}")
    if enable_monitor and args.stage2:
        logger.info(f"PE Stage 2 Enabled: {args.stage2} (Redis task creation)")
    elif args.stage2 and not enable_monitor:
        logger.warning("Stage 2 requires monitor to be enabled (use --disable-monitor to turn off)")
    if args.coder_monitor and args.stage2:
        logger.info(f"Coder Stage 2 Enabled: Will create PE review tasks")
    if enable_polling:
        logger.info(f"Polling Interval: {args.polling_interval}s")
    if enforce_json:
        logger.info(f"JSON Enforcement: ENABLED (strict validation with retry)")
    if enable_polling:
        logger.info(f"Polling Timeout: {args.polling_timeout}s")
    if not args.no_compact:
        logger.info(f"JSONL Auto-Compact: ENABLED ({args.compact_threshold:,} char threshold, {args.compact_max_value:,} char max value, preserve {args.compact_preserve_lines} lines)")
    else:
        logger.info(f"JSONL Auto-Compact: DISABLED")
    
    # Create orchestrator with specified config files
    orchestrator = MLParallelAgentOrchestrator(
        coder_config=args.coder_config,
        pe_config=args.pe_config,
        workspace_dir=args.workspace,
        verbose=args.verbose,
        enforce_json=enforce_json,
        no_compact=args.no_compact,
        compact_threshold=args.compact_threshold,
        compact_max_value=args.compact_max_value,
        compact_preserve_lines=args.compact_preserve_lines
    )
    
    # Prepare polling configuration if enabled
    polling_config = None
    if enable_polling:
        polling_config = {
            'interval': args.polling_interval,
            'timeout': args.polling_timeout,
            'max_polls': args.polling_max_polls,
            'log_frequency': args.polling_log_frequency,
            'max_retries': 3,
            'retry_delay': 5,
            'pe_delay': 3
        }
        
        # Pass session IDs if resuming
        if args.resume_coder_session:
            orchestrator.coder_session_id = args.resume_coder_session
            logger.info(f"📌 Resuming Coder session: {args.resume_coder_session}")
        
        if args.resume_pe_session:
            orchestrator.pe_session_id = args.resume_pe_session
            logger.info(f"📌 Resuming PE session: {args.resume_pe_session}")
    
    try:
        # Run parallel agents with optional polling
        results = await orchestrator.run_parallel_agents(
            enable_polling=enable_polling,
            polling_config=polling_config,
            enable_monitor=enable_monitor,
            enable_stage2=args.stage2,  # Pass stage2 flag for both PE and Coder monitors
            enable_coder_monitor=args.coder_monitor
        )
        
        # Print results
        logger.info("\n" + "="*80)
        logger.info("EXECUTION RESULTS")
        logger.info("="*80)
        
        if results.get("session_id"):
            logger.info("✅ Execution successful!")
            logger.info(f"📁 Workspace: {results.get('metrics', {}).get('workspace')}")
            logger.info(f"🔧 Optimization Feedback Count: {results.get('feedback_count', 0)}")
            logger.info(f"📦 Artifacts: {results.get('artifacts')}")
            logger.info(f"⏱️ Execution Time: {results.get('execution_time', 0):.2f}s")
            if results.get('polling_enabled'):
                logger.info(f"📊 Polling Active: Yes")
                
                # Display session IDs for potential resumption
                if hasattr(orchestrator, 'coder_session_id') and orchestrator.coder_session_id:
                    logger.info(f"📌 Coder Session ID (for resumption): {orchestrator.coder_session_id}")
                if hasattr(orchestrator, 'pe_session_id') and orchestrator.pe_session_id:
                    logger.info(f"📌 PE Session ID (for resumption): {orchestrator.pe_session_id}")
            
            # Print optimization suggestions summary
            if results.get('optimization_suggestions'):
                logger.info("\n📊 Optimization Feedback Summary:")
                for i, suggestion in enumerate(results['optimization_suggestions'], 1):
                    logger.info(f"  {i}. {suggestion.get('category', 'N/A')} "
                              f"(Priority: {suggestion.get('priority', 'N/A')})")
        else:
            logger.error(f"❌ Execution failed: {results.get('error')}")
        
    finally:
        await orchestrator.cleanup()
    
    logger.info("\n" + "="*80)
    logger.info("ML OPTIMIZATION COMPLETE")
    logger.info("="*80)


if __name__ == "__main__":
    # Run the async main function
    asyncio.run(main())