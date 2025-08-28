"""
Stage 1/2: Concurrent Feedback Monitor with optional Redis task creation
This monitor runs continuously without timeout, checking for PE feedback.
Stage 1: Logging only
Stage 2: Creates hook-eligible Redis tasks for feedback injection
Now includes termination signal checking for graceful shutdown.
"""

import asyncio
import json
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


async def monitor_pe_feedback_stage1(orchestrator, session_id: str, enable_stage2: bool = False) -> None:
    """
    Stage 1/2: Monitor PE feedback with optional Redis task creation.
    This runs concurrently with the blocking polling wrapper.
    Runs until termination signal received or cancelled.
    
    Args:
        orchestrator: The orchestrator instance
        session_id: The session ID for this PE run
        enable_stage2: If True, creates Redis tasks for hook injection (Stage 2)
    """
    stage = "STAGE2" if enable_stage2 else "STAGE1"
    logger.info(f"[{stage}-MONITOR] Starting continuous feedback monitor for session {session_id}")
    logger.info(f"[{stage}-MONITOR] Monitor will run until termination signal or cancellation")
    
    if enable_stage2:
        logger.info(f"[{stage}-MONITOR] Stage 2 enabled - will create Redis tasks for hook injection")
        # Import the task creation function
        from .agent_runners import create_hook_eligible_task
    else:
        logger.info(f"[{stage}-MONITOR] Stage 1 mode - logging only, no Redis tasks")
    
    check_count = 0
    feedback_count = 0
    should_terminate = False
    
    # Setup termination checking
    async def check_termination_signal():
        """Check Redis for termination signal"""
        if hasattr(orchestrator, 'redis_client') and orchestrator.redis_client:
            try:
                # Check workflow terminated flag
                terminated = orchestrator.redis_client.get("WORKFLOW_TERMINATED")
                if terminated and terminated.lower() == "true":
                    reason = orchestrator.redis_client.get("TERMINATION_REASON") or "Unknown"
                    logger.info(f"[{stage}-MONITOR] Termination signal detected: {reason}")
                    return True
                    
                # Check PE termination signal
                pe_signal = orchestrator.redis_client.get("PE_TERMINATION_SIGNAL")
                if pe_signal and pe_signal.lower() == "true":
                    logger.info(f"[{stage}-MONITOR] PE termination signal detected")
                    return True
                    
            except Exception as e:
                logger.debug(f"[{stage}-MONITOR] Error checking termination: {e}")
        return False
    
    try:
        # Wait for PE to start
        logger.info(f"[{stage}-MONITOR] Waiting 15 seconds for PE to start...")
        await asyncio.sleep(15)
        
        # Run until termination signal
        while not should_terminate:
            check_count += 1
            
            # Check for PE feedback file in comm_dir - use agent_id
            pe_agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
            feedback_file = orchestrator.comm_dir / f"{pe_agent_id}_feedback.json"
            
            if feedback_file.exists():
                try:
                    with open(feedback_file, 'r') as f:
                        feedback_data = json.load(f)
                    
                    feedback_count += 1
                    logger.info(f"[{stage}-MONITOR] ✓ Found feedback #{feedback_count}: {feedback_file}")
                    logger.info(f"[{stage}-MONITOR] Feedback content: {json.dumps(feedback_data, indent=2)}")
                    
                    # Check if this is an approval signal
                    if feedback_data.get("feedback_type") == "approved":
                        logger.info(f"[{stage}-MONITOR] 🎉 PE APPROVAL detected - workflow should terminate")
                        # Update termination controller if available
                        if hasattr(orchestrator, 'termination_controller'):
                            orchestrator.termination_controller.handle_pe_approval(feedback_data)
                    
                    # Track in orchestrator
                    if hasattr(orchestrator, 'feedback_count'):
                        orchestrator.feedback_count += 1
                    
                    if hasattr(orchestrator, 'optimization_suggestions'):
                        orchestrator.optimization_suggestions.append({
                            "source": f"{stage.lower()}_monitor",
                            "timestamp": datetime.now().isoformat(),
                            "feedback": feedback_data,
                            "check_number": check_count
                        })
                    
                    # Stage 2: Create Redis task for hook injection
                    if enable_stage2:
                        logger.info(f"[{stage}-MONITOR] Creating Redis task for hook injection...")
                        task_created = create_hook_eligible_task(
                            orchestrator,
                            session_id,
                            feedback_data,
                            feedback_count
                        )
                        if task_created:
                            logger.info(f"[{stage}-MONITOR] ✅ Redis task created successfully")
                        else:
                            logger.error(f"[{stage}-MONITOR] ❌ Failed to create Redis task")
                    
                    # Move or rename file to avoid re-processing
                    processed_file = feedback_file.with_suffix('.processed')
                    feedback_file.rename(processed_file)
                    logger.info(f"[{stage}-MONITOR] Moved processed file to: {processed_file}")
                    
                except Exception as e:
                    logger.error(f"[{stage}-MONITOR] Error reading feedback file: {e}")
            
            # Also check JSONL file - use agent_id from config
            pe_agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
            pe_jsonl = orchestrator.comm_dir / f"{pe_agent_id}.jsonl"
            if pe_jsonl.exists():
                try:
                    with open(pe_jsonl, 'r') as f:
                        lines = f.readlines()
                        for line in lines[-10:]:  # Check last 10 lines
                            if '"type":"feedback"' in line or '"feedback"' in line:
                                logger.info(f"[{stage}-MONITOR] Found feedback in JSONL: {line[:100]}...")
                                break
                except Exception as e:
                    logger.debug(f"[{stage}-MONITOR] Could not read JSONL: {e}")
            
            # Sleep for 10 seconds before next check
            await asyncio.sleep(10)
            
            # Log status every minute (6 checks)
            if check_count % 6 == 0:
                logger.info(f"[{stage}-MONITOR] Still monitoring... Check #{check_count}, Feedback found: {feedback_count}, No timeout")
                
    except asyncio.CancelledError:
        logger.info(f"[{stage}-MONITOR] Monitor cancelled after {check_count} checks, found {feedback_count} feedback items")
        raise
    except Exception as e:
        logger.error(f"[{stage}-MONITOR] Monitor error: {e}")
        import traceback
        logger.error(f"[{stage}-MONITOR] Traceback: {traceback.format_exc()}")
    finally:
        logger.info(f"[{stage}-MONITOR] Monitor ending - Total checks: {check_count}, Feedback found: {feedback_count}")