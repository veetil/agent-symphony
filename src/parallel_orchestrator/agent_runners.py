#!/usr/bin/env python3
"""
agent_runners.py - The run_coder_agent and run_pe_agent methods
Extracted from parallel_agents_ml.py lines 601-989
"""

import json
import asyncio
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional

from .json_utils import extract_and_validate_json
from .json_validator import validate_agent_response, JSONValidator

# Import SessionCapture for session ID extraction
import sys
import os

# Import ClaudeExecutor for token-aware execution
from core.claude_utils import ClaudeExecutor
from monitoring.session_capture import SessionCapture

# Import JSON enforcer for retry mechanism
from core.json_enforcer import JSONEnforcer, PE_SCHEMA, CODER_SCHEMA

# Import polling wrappers
from polling.agent_polling_wrapper import PEAgentPollingWrapper, CoderAgentPollingWrapper
from polling.polling_config import PollingConfig

logger = logging.getLogger(__name__)


async def run_coder_agent(orchestrator, session_id: str) -> Dict[str, Any]:
    """
    Run the Coder agent with ML-focused prompt from config.
    From lines 601-692 of original file.
    
    The Coder agent:
    1. Reads task.md file
    2. Implements the neural network
    3. Gets interrupted by hook feedback
    4. Adjusts implementation based on feedback
    
    Args:
        orchestrator: The orchestrator instance with configs and workspace
        session_id: Session ID for this execution
        
    Returns:
        Coder execution result with metrics
        
    CRITICAL FLAGS:
    - --output-format stream-json: Required for JSONL output
    - --dangerously-skip-permissions: Allows file operations
    - --verbose: Provides detailed logging
    """
    logger.info("🤖 Starting ML Coder agent...")
    
    # Initialize SessionCapture for Coder agent
    coder_session_capture = SessionCapture(agent_type="coder")
    
    # Get Coder prompt from config file
    prompt = orchestrator.coder_config['prompt']['main']
    
    # JSONL output file for Coder's stream - use agent_id from config (fallback to session_id)
    coder_agent_id = orchestrator.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
    coder_jsonl = orchestrator.comm_dir / f"{coder_agent_id}.jsonl"
    
    # Build Claude command with required flags
    cmd = [
        "claude",
        "-p", prompt,
        "--output-format", "stream-json",  # CRITICAL: Must be stream-json
        "--verbose",
        "--dangerously-skip-permissions"  # Allow file operations
    ]
    
    # Log FULL command for debugging
    logger.info(f"🔍 [DEBUG] Full Coder command: {' '.join(cmd)}")
    logger.info(f"📁 Working directory: {orchestrator.workspace}")
    logger.info(f"📄 Output JSONL: {coder_jsonl}")
    
    try:
        # Set up environment variables for agent type identification
        env = os.environ.copy()
        env['CLAUDE_AGENT_TYPE'] = 'coder'
        env['CLAUDE_AGENT_ID'] = coder_agent_id  # Use agent_id instead of session_id
        
        logger.info(f"🔧 Setting environment variables for Coder agent:")
        logger.info(f"   CLAUDE_AGENT_TYPE = coder")
        logger.info(f"   CLAUDE_AGENT_ID = {coder_agent_id}")
        
        # Execute Coder subprocess asynchronously
        with open(coder_jsonl, 'w', buffering=1) as jsonl_file:  # Line buffering
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(orchestrator.workspace),  # Run in workspace directory
                env=env  # Pass modified environment
            )
            
            logger.info(f"🚀 ML Coder process started (PID: {process.pid})")
            
            # Stream output to JSONL file line by line
            line_count = 0
            final_response = None  # Track final response for validation
            
            async for line in process.stdout:
                if line:
                    line_str = line.decode('utf-8').strip()
                    jsonl_file.write(line_str + '\n')
                    jsonl_file.flush()  # Ensure immediate write
                    line_count += 1
                    
                    # Process line through SessionCapture to extract session ID
                    coder_session_capture.process_line(line_str)
                    
                    # Log key events for monitoring
                    try:
                        data = json.loads(line_str)
                        if data.get('type') == 'tool_use':
                            tool_name = data.get('name', 'unknown')
                            logger.info(f"🔧 Coder using tool: {tool_name}")
                            
                            # Track file creation for optimization opportunities
                            if tool_name == 'write_to_file':
                                orchestrator.optimization_suggestions.append({
                                    "event": "file_created",
                                    "timestamp": datetime.now().isoformat()
                                })
                                
                        elif data.get('type') == 'completion':
                            logger.info(f"✅ Coder completed")
                        
                        # Check for final response
                        if data.get('type') in ['result', 'assistant']:
                            if data.get('type') == 'result' and data.get('result'):
                                final_response = data.get('result')
                            elif data.get('type') == 'assistant' and 'text' in data:
                                final_response = data.get('text')
                                
                    except json.JSONDecodeError:
                        pass  # Not all lines are JSON
            
            # Wait for completion
            await process.wait()
            logger.info(f"✅ Coder process completed (exit code: {process.returncode})")
            logger.info(f"📄 Total output lines: {line_count}")
            
            # Validate Coder response JSON
            if final_response:
                validation_result = validate_agent_response(final_response, 'coder', attempt=0)
                
                if not validation_result['valid']:
                    logger.error(f"❌ Coder agent returned invalid JSON!")
                    logger.error(f"   Errors: {', '.join(validation_result['errors'])}")
                    logger.error(f"   Response preview: {final_response[:200]}...")
                    
                    # Log what would have been the retry prompt
                    if validation_result['retry_prompt']:
                        logger.info("📝 JSON enforcement that SHOULD have been applied:")
                        logger.info(validation_result['retry_prompt'])
                    
                    # Create a warning for future runs
                    logger.warning("⚠️ Coder agent JSON validation failed - future runs should implement retry logic")
                else:
                    logger.info("✅ Coder response passed JSON validation")
            
            # Extract captured session ID
            captured_session_id = coder_session_capture.get_session_id()
            if captured_session_id:
                logger.info(f"📌 Captured Coder session ID: {captured_session_id}")
                # Store in orchestrator for potential resumption
                if hasattr(orchestrator, 'coder_session_id'):
                    orchestrator.coder_session_id = captured_session_id
                else:
                    # Add attribute if it doesn't exist (backward compatibility)
                    setattr(orchestrator, 'coder_session_id', captured_session_id)
            else:
                logger.warning("⚠️ No session ID captured from Coder agent")
            
            return {
                "success": True,
                "lines": line_count,
                "jsonl_file": str(coder_jsonl),
                "session_id": captured_session_id
            }
            
    except Exception as e:
        logger.error(f"❌ Coder execution failed: {e}")
        return {"error": str(e), "success": False}


async def run_pe_agent(orchestrator, session_id: str, coder_jsonl_path: str) -> None:
    """
    Run PE agent with ML optimization focus to review Coder's output.
    From lines 694-989 of original file.
    
    The PE agent:
    1. Reads Coder's JSONL output
    2. Reviews created files
    3. Writes JSON feedback to file
    4. Feedback is picked up by orchestrator
    
    Args:
        orchestrator: The orchestrator instance with configs and workspace
        session_id: Session ID for this execution
        coder_jsonl_path: Path to Coder's JSONL output file
        
    CRITICAL REQUIREMENTS:
    - PE must NOT edit Coder's JSONL file
    - PE must write feedback as JSON to separate file
    - Feedback must have correct schema (feedback_type, message)
    - PE must also use stream-json output format
    """
    logger.info("🤖 Starting ML Performance Engineering agent...")
    
    # Initialize SessionCapture for PE agent
    pe_session_capture = SessionCapture(agent_type="pe")
    
    # Build PE prompt from config components
    json_enforcement = orchestrator.pe_config['prompt']['json_enforcement']
    main_prompt = orchestrator.pe_config['prompt']['main']
    review_process = orchestrator.pe_config['prompt']['review_process'].format(
        coder_jsonl_path=coder_jsonl_path
    )
    
    # Get PE agent_id from config (fallback to session_id)
    pe_agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
    
    # Create feedback file path for PE to write to - use agent_id
    feedback_file = orchestrator.comm_dir / f"{pe_agent_id}_feedback.json"
    
    # Combine all parts of the PE prompt
    # CRITICAL: PE must understand not to edit JSONL
    pe_prompt = f"""You are reviewing an ML implementation.

**CODER'S OUTPUT FILE:** {coder_jsonl_path}

{json_enforcement}

**INSTRUCTIONS:**
1. Read the JSONL file at {coder_jsonl_path} to understand what the Coder has implemented
2. Review the created files for optimization opportunities
3. Write your JSON feedback to: {feedback_file}
4. Then respond with the EXACT SAME JSON (do not try to edit the JSONL file)

**IMPORTANT:**
- DO NOT edit or append to the JSONL file
- Write your feedback JSON to {feedback_file} using the Write tool
- After writing the file, respond with the same JSON content

{main_prompt}

{review_process}"""
    
    # PE output file for its JSONL stream - use agent_id from config
    pe_jsonl = orchestrator.comm_dir / f"{pe_agent_id}.jsonl"
    
    # Build PE command with same flags as Coder
    cmd = [
        "claude",
        "-p", pe_prompt,
        "--output-format", "stream-json",  # CRITICAL: Must match Coder
        "--verbose",
        "--dangerously-skip-permissions"
    ]
    
    # CRITICAL: Assert format requirements to catch config errors
    assert "--output-format" in cmd, "PE agent MUST have --output-format flag"
    assert "stream-json" in cmd, "PE agent MUST use stream-json format"
    assert "--dangerously-skip-permissions" in cmd, "PE agent MUST have --dangerously-skip-permissions flag"
    
    # Log FULL command for debugging
    logger.info(f"🔍 [DEBUG] Full PE command: {' '.join(cmd)}")
    logger.info(f"📁 Working directory: {orchestrator.workspace}")
    logger.info(f"📄 Output file: {pe_jsonl}")
    
    try:
        # Set up environment variables for agent type identification
        env = os.environ.copy()
        env['CLAUDE_AGENT_TYPE'] = 'pe'
        env['CLAUDE_AGENT_ID'] = pe_agent_id  # Use agent_id instead of session_id
        
        logger.info(f"🔧 Setting environment variables for PE agent:")
        logger.info(f"   CLAUDE_AGENT_TYPE = pe")
        logger.info(f"   CLAUDE_AGENT_ID = {pe_agent_id}")
        
        # Execute PE subprocess asynchronously
        with open(pe_jsonl, 'w', buffering=1) as jsonl_file:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(orchestrator.workspace),  # Same workspace as Coder
                env=env  # Pass modified environment
            )
            
            logger.info(f"🚀 PE process started (PID: {process.pid})")
            
            # Stream output and look for optimization feedback
            line_count = 0
            all_lines = []  # Keep all lines for parsing
            final_response = None  # Track the final response for validation
            
            async for line in process.stdout:
                if line:
                    line_str = line.decode('utf-8').strip()
                    jsonl_file.write(line_str + '\n')
                    jsonl_file.flush()
                    all_lines.append(line_str)
                    line_count += 1
                    
                    # Process line through SessionCapture to extract session ID
                    pe_session_capture.process_line(line_str)
                    
                    # Check if this is the final result/response
                    try:
                        entry = json.loads(line_str)
                        if entry.get('type') in ['result', 'assistant']:
                            # This could be the agent's final response
                            if entry.get('type') == 'result' and entry.get('result'):
                                final_response = entry.get('result')
                            elif entry.get('type') == 'assistant' and 'text' in entry:
                                final_response = entry.get('text')
                    except:
                        pass
            
            # Wait for process to complete
            await process.wait()
            
            logger.info(f"✅ PE process completed (exit code: {process.returncode})")
            logger.info(f"📄 Total output lines: {line_count}")
            
            if process.returncode != 0:
                stderr = await process.stderr.read()
                logger.error(f"❌ PE process failed with exit code {process.returncode}")
                if stderr:
                    logger.error(f"Stderr: {stderr.decode('utf-8')}")
                return
            
            # Validate PE response JSON
            if final_response:
                validation_result = validate_agent_response(final_response, 'pe', attempt=0)
                
                if not validation_result['valid']:
                    logger.error(f"❌ PE agent returned invalid JSON!")
                    logger.error(f"   Errors: {', '.join(validation_result['errors'])}")
                    logger.error(f"   Response preview: {final_response[:200]}...")
                    
                    # Log what would have been the retry prompt
                    if validation_result['retry_prompt']:
                        logger.info("📝 JSON enforcement that SHOULD have been applied:")
                        logger.info(validation_result['retry_prompt'])
                    
                    # Create a warning task for future runs
                    logger.warning("⚠️ PE agent JSON validation failed - future runs should implement retry logic")
                else:
                    logger.info("✅ PE response passed JSON validation")
            
            # Parse PE feedback for optimization suggestions
            # This is where we extract the JSON feedback and queue it
            try:
                pe_feedback = None
                
                # First, check if PE wrote feedback to the feedback file
                # This is the preferred method - use agent_id for consistency
                feedback_file = orchestrator.comm_dir / f"{pe_agent_id}_feedback.json"
                if feedback_file.exists():
                    logger.info(f"📄 Found PE feedback file: {feedback_file}")
                    try:
                        with open(feedback_file, 'r') as f:
                            pe_feedback = json.load(f)
                        logger.info(f"✅ Loaded feedback from file")
                    except Exception as e:
                        logger.error(f"❌ Failed to load feedback file: {e}")
                
                # If no feedback file, parse from JSONL stream
                # This is a fallback method
                if not pe_feedback:
                    for line_str in all_lines:
                        if not line_str.strip():
                            continue
                        try:
                            entry = json.loads(line_str)
                            
                            # Check for tool_use of Write tool (PE writing feedback file)
                            if entry.get('type') == 'assistant':
                                message = entry.get('message', {})
                                content = message.get('content', [])
                                for item in content:
                                    if item.get('type') == 'tool_use' and item.get('name') == 'Write':
                                        tool_input = item.get('input', {})
                                        if 'pe_feedback' in tool_input.get('file_path', ''):
                                            # PE is writing feedback file, extract content
                                            file_content = tool_input.get('content', '')
                                            pe_feedback = extract_and_validate_json(file_content)
                                            if pe_feedback:
                                                logger.info(f"✅ Extracted feedback from Write tool use")
                                                break
                            
                            # Check both 'result' and 'assistant' message types for direct JSON
                            if entry.get('type') in ['result', 'assistant']:
                                # For 'result' type, get the result content
                                if entry.get('type') == 'result' and entry.get('result'):
                                    result_content = entry.get('result')
                                    # Validate JSON even for result messages
                                    pe_feedback = extract_and_validate_json(result_content)
                                    if pe_feedback:
                                        logger.info(f"✅ Extracted feedback from 'result' message")
                                        break
                                    else:
                                        # Log JSON validation error for debugging
                                        logger.error(f"❌ JSON VALIDATION FAILED for 'result' message")
                                        logger.error(f"   Result content: {result_content[:200]}...")
                                        logger.error(f"   Expected JSON format with 'feedback_type' and 'message' fields")
                                        logger.error(f"   Valid feedback_type values: optimization, approved, continue, error")
                                # For 'assistant' type, check if text content contains valid JSON
                                elif entry.get('type') == 'assistant':
                                    # Check text field
                                    if 'text' in entry:
                                        text_content = entry.get('text')
                                        pe_feedback = extract_and_validate_json(text_content)
                                        if pe_feedback:
                                            logger.info(f"✅ Extracted feedback from 'assistant' text message")
                                            break
                                    # Also check message.content for text items
                                    elif 'message' in entry:
                                        message = entry.get('message', {})
                                        content = message.get('content', [])
                                        for item in content:
                                            if item.get('type') == 'text':
                                                text_content = item.get('text', '')
                                                pe_feedback = extract_and_validate_json(text_content)
                                                if pe_feedback:
                                                    logger.info(f"✅ Extracted feedback from 'assistant' content text")
                                                    break
                                        if pe_feedback:
                                            break
                        except json.JSONDecodeError:
                            continue
                
                if pe_feedback:
                    # Extract standard fields with defaults
                    feedback_type = pe_feedback.get('feedback_type')
                    message = pe_feedback.get('message')
                    category = pe_feedback.get('category', 'general')
                    priority = pe_feedback.get('priority', 'normal')
                    
                    logger.info(f"📊 PE feedback type: {feedback_type}")
                    logger.info(f"📈 Category: {category}, Priority: {priority}")
                    
                    # Log ALL fields provided by PE agent
                    all_fields = list(pe_feedback.keys())
                    standard_fields = ['feedback_type', 'message', 'category', 'priority']
                    extra_fields = [f for f in all_fields if f not in standard_fields]
                    if extra_fields:
                        logger.info(f"📋 Additional PE fields provided: {', '.join(extra_fields)}")
                    
                    if message:
                        logger.info(f"📝 PE message preview: {message[:200]}...")
                    
                    # Create hook-eligible task for ALL feedback types
                    if feedback_type and message:
                        orchestrator.feedback_count += 1
                        task_id = f"ml_feedback_{session_id}_{orchestrator.feedback_count}"
                        
                        # Log Redis queue status BEFORE creating task
                        queue_length_before = orchestrator.redis_client.client.llen("coder_agent:tasks")
                        logger.info(f"📊 Redis queue 'coder_agent:tasks' length BEFORE: {queue_length_before}")
                        
                        # Create task data with ALL fields from PE feedback
                        # This preserves research_insights, optimization_suggestions, benchmark_targets, etc.
                        task_data = pe_feedback.copy()  # Include ALL fields
                        
                        # Ensure required fields are present (backward compatibility)
                        task_data['message'] = message
                        task_data['category'] = category
                        task_data['feedback_type'] = feedback_type
                        task_data['priority'] = priority
                        
                        # Create the complete task structure
                        complete_task = {
                            "id": task_id,
                            "type": "pe_feedback",
                            "hook_eligible": True,  # Boolean, not string!
                            "data": task_data,  # Now includes ALL PE feedback fields
                            "priority": priority,
                            "timestamp": datetime.now().isoformat(),
                            "session_id": session_id
                        }
                        
                        # Directly push to Redis queue
                        try:
                            task_json = json.dumps(complete_task)
                            orchestrator.redis_client.client.lpush("coder_agent:tasks", task_json)
                            success = True
                            
                            # Store task metadata
                            orchestrator.redis_client.client.hset(f"task:{task_id}", mapping={
                                "status": "queued",
                                "created_at": datetime.now().isoformat(),
                                "hook_eligible": "true",
                                "feedback_type": feedback_type
                            })
                            
                            logger.info(f"✅ Directly pushed hook-eligible task to Redis")
                            logger.info(f"   Task ID: {task_id}")
                            logger.info(f"   Task structure: id={task_id}, hook_eligible=True (boolean)")
                            logger.info(f"   Data fields: feedback_type={feedback_type}, priority={priority}")
                            
                        except Exception as e:
                            logger.error(f"❌ Failed to push task to Redis: {e}")
                            success = False
                        
                        # Log Redis queue status AFTER creating task
                        queue_length_after = orchestrator.redis_client.client.llen("coder_agent:tasks")
                        logger.info(f"📊 Redis queue 'coder_agent:tasks' length AFTER: {queue_length_after}")
                        logger.info(f"📊 Queue change: {queue_length_before} -> {queue_length_after}")
                        
                        if success:
                            logger.info(f"✅ Successfully created hook-eligible task #{orchestrator.feedback_count}")
                            
                            # Verify task is in queue
                            last_task = orchestrator.redis_client.client.lindex("coder_agent:tasks", 0)
                            if last_task:
                                try:
                                    parsed = json.loads(last_task)
                                    logger.info(f"✅ Verified task in queue: id={parsed.get('id')}, hook_eligible={parsed.get('hook_eligible')}")
                                except:
                                    logger.info(f"📄 Raw task in queue: {last_task[:100]}...")
                            
                            orchestrator.optimization_suggestions.append({
                                "feedback_num": orchestrator.feedback_count,
                                "feedback_type": feedback_type,
                                "category": category,
                                "priority": priority,
                                "timestamp": datetime.now().isoformat()
                            })
                        else:
                            logger.warning(f"⚠️ Failed to create hook-eligible task for feedback type: {feedback_type}")
                    
                    # Log specific feedback types
                    if feedback_type == 'approved':
                        logger.info(f"✅ PE approved the ML implementation")
                    elif feedback_type == 'error':
                        logger.warning(f"❌ PE reported an error in the implementation")
                    elif feedback_type == 'continue':
                        logger.info(f"➡️ PE suggests continuing with modifications")
                else:
                    logger.warning(f"⚠️ Could not extract PE feedback from output")
                
                # Extract captured session ID
                captured_session_id = pe_session_capture.get_session_id()
                if captured_session_id:
                    logger.info(f"📌 Captured PE session ID: {captured_session_id}")
                    # Store in orchestrator for potential resumption
                    if hasattr(orchestrator, 'pe_session_id'):
                        orchestrator.pe_session_id = captured_session_id
                    else:
                        # Add attribute if it doesn't exist (backward compatibility)
                        setattr(orchestrator, 'pe_session_id', captured_session_id)
                else:
                    logger.warning("⚠️ No session ID captured from PE agent")
                    
            except Exception as e:
                logger.error(f"❌ Failed to parse PE response: {e}")
            
    except Exception as e:
        logger.error(f"❌ PE execution failed: {e}")


async def run_pe_agent_with_enforcement(orchestrator, session_id: str, coder_jsonl_path: str, max_retries: int = 3) -> Dict[str, Any]:
    """
    Run PE agent with JSON enforcement and retry mechanism.
    
    This enhanced version uses JSONEnforcer to ensure PE returns valid JSON,
    with up to 3 retries and escalating warnings.
    
    Args:
        orchestrator: The orchestrator instance
        session_id: Session ID for this execution
        coder_jsonl_path: Path to Coder's JSONL output
        max_retries: Maximum retry attempts (default 3)
        
    Returns:
        Dict with execution results and metrics
    """
    logger.info("🤖 Starting PE agent with JSON enforcement...")
    
    # Initialize JSON enforcer
    json_enforcer = JSONEnforcer(logger)
    
    # Initialize SessionCapture for PE agent
    pe_session_capture = SessionCapture(agent_type="pe")
    
    # Get PE agent_id from config
    pe_agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
    
    # Create feedback file path
    feedback_file = orchestrator.comm_dir / f"{pe_agent_id}_feedback.json"
    
    # Build base PE prompt from config
    json_enforcement = orchestrator.pe_config['prompt']['json_enforcement']
    main_prompt = orchestrator.pe_config['prompt']['main']
    review_process = orchestrator.pe_config['prompt']['review_process'].format(
        coder_jsonl_path=coder_jsonl_path
    )
    
    base_prompt = f"""You are reviewing an ML implementation.

**CODER'S OUTPUT FILE:** {coder_jsonl_path}

{json_enforcement}

**INSTRUCTIONS:**
1. Read the JSONL file at {coder_jsonl_path} to understand what the Coder has implemented
2. Review the created files for optimization opportunities
3. Write your JSON feedback to: {feedback_file}
4. Then respond with the EXACT SAME JSON (do not try to edit the JSONL file)

**IMPORTANT:**
- DO NOT edit or append to the JSONL file
- Write your feedback JSON to {feedback_file} using the Write tool
- After writing the file, respond with the same JSON content

{main_prompt}

{review_process}"""
    
    # Define execution function for JSONEnforcer
    async def execute_pe_agent(prompt: str) -> str:
        """Execute PE agent and return the final response text."""
        pe_jsonl = orchestrator.comm_dir / f"{pe_agent_id}.jsonl"
        
        # Build command
        cmd = [
            orchestrator.claude_command,
            "-p", prompt
        ]
        
        # Add stream-json output format
        cmd.extend(["--output-format", "stream-json"])
        
        # Add verbose flag if requested
        if orchestrator.verbose:
            cmd.append("--verbose")
        
        # Add dangerous flag if set
        if hasattr(orchestrator, 'dangerously_skip_permissions') and orchestrator.dangerously_skip_permissions:
            cmd.append("--dangerously-skip-permissions")
        
        # Set up environment with PE agent type
        env = os.environ.copy()
        env['CLAUDE_AGENT_TYPE'] = 'pe'
        if orchestrator.workspace:
            env['CLAUDE_WORKSPACE'] = str(orchestrator.workspace)
        
        final_response = None
        result_content = None  # Store raw result for fallback
        
        try:
            with open(pe_jsonl, 'w', buffering=1) as jsonl_file:
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=str(orchestrator.workspace),
                    env=env
                )
                
                logger.info(f"🚀 PE process started (PID: {process.pid})")
                
                async for line in process.stdout:
                    if line:
                        line_str = line.decode('utf-8').strip()
                        jsonl_file.write(line_str + '\n')
                        jsonl_file.flush()
                        
                        # Extract final response
                        try:
                            entry = json.loads(line_str)
                            if entry.get('type') == 'result' and entry.get('result'):
                                result_content = entry.get('result')  # Store raw result
                                final_response = result_content
                            elif entry.get('type') == 'assistant' and 'text' in entry:
                                # Sometimes the response comes in assistant messages
                                final_response = entry.get('text')
                        except:
                            pass
                
                await process.wait()
                
                if process.returncode != 0:
                    stderr = await process.stderr.read()
                    error_msg = f"Process failed with exit code {process.returncode}"
                    if stderr:
                        error_msg += f": {stderr.decode('utf-8')}"
                    logger.error(f"❌ {error_msg}")
                    return None
                
                # Store result content for fallback
                if result_content and hasattr(execute_pe_agent, 'last_result'):
                    execute_pe_agent.last_result = result_content
                elif result_content:
                    execute_pe_agent.last_result = result_content
                
                return final_response
                
        except Exception as e:
            logger.error(f"❌ PE execution error: {e}")
            return None
    
    # Use JSONEnforcer to ensure valid response
    response_json, attempts, errors = await json_enforcer.enforce_json_response(
        execute_func=execute_pe_agent,
        base_prompt=base_prompt,
        agent_type="PE",
        schema=PE_SCHEMA,
        max_retries=max_retries
    )
    
    # Process the validated response
    if response_json:
        logger.info(f"✅ PE agent returned valid JSON after {attempts} attempt(s)")
        
        # Process the feedback
        feedback_type = response_json.get('feedback_type')
        message = response_json.get('message')
        category = response_json.get('category', 'general')
        priority = response_json.get('priority', 'normal')
        
        logger.info(f"📊 PE feedback type: {feedback_type}")
        logger.info(f"📈 Category: {category}, Priority: {priority}")
        
        # Log ALL fields
        all_fields = list(response_json.keys())
        standard_fields = ['feedback_type', 'message', 'termination_signal', 'is_error']
        extra_fields = [f for f in all_fields if f not in standard_fields]
        if extra_fields:
            logger.info(f"📋 Additional PE fields: {', '.join(extra_fields)}")
        
        # Create hook-eligible task
        if feedback_type and message:
            orchestrator.feedback_count += 1
            task_id = f"ml_feedback_{session_id}_{orchestrator.feedback_count}"
            
            # Create task with ALL fields preserved
            task_data = response_json.copy()
            task_data['message'] = message
            task_data['category'] = category
            task_data['feedback_type'] = feedback_type
            task_data['priority'] = priority
            
            complete_task = {
                "id": task_id,
                "type": "pe_feedback",
                "hook_eligible": True,
                "data": task_data,
                "priority": priority,
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id
            }
            
            # Push to Redis
            try:
                task_json = json.dumps(complete_task)
                orchestrator.redis_client.client.lpush("coder_agent:tasks", task_json)
                logger.info(f"✅ Created hook-eligible task #{orchestrator.feedback_count}")
                
                orchestrator.optimization_suggestions.append({
                    "feedback_num": orchestrator.feedback_count,
                    "feedback_type": feedback_type,
                    "category": category,
                    "priority": priority,
                    "timestamp": datetime.now().isoformat(),
                    "enforced": True,
                    "attempts": attempts
                })
            except Exception as e:
                logger.error(f"❌ Failed to create task: {e}")
        else:
            logger.warning(f"⚠️ Missing required fields for task creation: feedback_type={feedback_type}, message={bool(message)}")
        
        return {
            "success": True,
            "response": response_json,
            "attempts": attempts,
            "session_id": pe_session_capture.get_session_id()
        }
    else:
        logger.error(f"❌ PE agent failed to return valid JSON after {max_retries} attempts")
        logger.error(f"Errors encountered: {errors}")
        
        # Fallback: Use raw result field if available
        if hasattr(execute_pe_agent, 'last_result'):
            logger.warning("⚠️ FALLBACK: Using raw 'result' field from JSONL")
            result_text = execute_pe_agent.last_result
            logger.info(f"📄 Raw result preview: {result_text[:500]}...")
            
            return {
                "success": False,
                "fallback": True,
                "raw_result": result_text,
                "errors": errors,
                "attempts": attempts,
                "session_id": pe_session_capture.get_session_id()
            }
        else:
            return {
                "success": False,
                "errors": errors,
                "attempts": attempts
            }


async def run_coder_agent_with_enforcement(orchestrator, session_id: str, max_retries: int = 3) -> Dict[str, Any]:
    """
    Run Coder agent with JSON enforcement and retry mechanism.
    
    This enhanced version uses JSONEnforcer to ensure Coder returns valid JSON,
    with up to 3 retries and escalating warnings. If all retries fail, 
    it falls back to using the raw 'result' field.
    
    Args:
        orchestrator: The orchestrator instance
        session_id: Session ID for this execution
        max_retries: Maximum retry attempts (default 3)
        
    Returns:
        Dict with execution results and metrics
    """
    logger.info("🤖 Starting Coder agent with JSON enforcement...")
    
    # Initialize JSON enforcer
    json_enforcer = JSONEnforcer(logger)
    
    # Initialize SessionCapture for Coder agent
    coder_session_capture = SessionCapture(agent_type="coder")
    
    # Get Coder agent_id from config
    coder_agent_id = orchestrator.coder_config.get('agent', {}).get('agent_id', f"coder_{session_id}")
    
    # Get base prompt from config
    base_prompt = orchestrator.coder_config['prompt']['main']
    
    # Define execution function for JSONEnforcer
    async def execute_coder_agent(prompt: str) -> str:
        """Execute Coder agent and return the final response text."""
        coder_jsonl = orchestrator.comm_dir / f"{coder_agent_id}.jsonl"
        
        # Build command
        cmd = [
            orchestrator.claude_command,
            "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        # Set up environment with Coder agent type
        env = os.environ.copy()
        env['CLAUDE_AGENT_TYPE'] = 'coder'
        if orchestrator.workspace:
            env['CLAUDE_WORKSPACE'] = str(orchestrator.workspace)
        
        final_response = None
        result_content = None  # Store raw result for fallback
        
        try:
            with open(coder_jsonl, 'w', buffering=1) as jsonl_file:
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    cwd=str(orchestrator.workspace),
                    env=env
                )
                
                logger.info(f"🚀 Coder process started (PID: {process.pid})")
                
                async for line in process.stdout:
                    if line:
                        line_str = line.decode('utf-8').strip()
                        jsonl_file.write(line_str + '\n')
                        jsonl_file.flush()
                        
                        # Extract final response
                        try:
                            entry = json.loads(line_str)
                            if entry.get('type') == 'result':
                                result_content = entry.get('result', '')  # Store raw result
                                if result_content:
                                    final_response = result_content
                            elif entry.get('type') == 'assistant' and 'text' in entry:
                                # Sometimes the response comes in assistant messages
                                final_response = entry.get('text')
                        except:
                            pass
                
                await process.wait()
                
                if process.returncode != 0:
                    stderr = await process.stderr.read()
                    error_msg = f"Process failed with exit code {process.returncode}"
                    if stderr:
                        error_msg += f": {stderr.decode('utf-8')}"
                    logger.error(f"❌ {error_msg}")
                    return None
                
                # Store result content for fallback
                if result_content and hasattr(execute_coder_agent, 'last_result'):
                    execute_coder_agent.last_result = result_content
                elif result_content:
                    execute_coder_agent.last_result = result_content
                
                return final_response
                
        except Exception as e:
            logger.error(f"❌ Coder execution error: {e}")
            return None
    
    # Use JSONEnforcer to ensure valid response
    response_json, attempts, errors = await json_enforcer.enforce_json_response(
        execute_func=execute_coder_agent,
        base_prompt=base_prompt,
        agent_type="Coder",
        schema=CODER_SCHEMA,
        max_retries=max_retries
    )
    
    # Process the response
    if response_json:
        logger.info(f"✅ Coder agent returned valid JSON after {attempts} attempt(s)")
        
        # Validate specific fields
        task_complete = response_json.get('task_complete', False)
        feedback_incorporated = response_json.get('feedback_incorporated', False)
        feedback_requested = response_json.get('feedback_requested', False)
        message = response_json.get('message', '')
        work_artifacts = response_json.get('work_artifacts', [])
        
        logger.info(f"📊 Coder status: task_complete={task_complete}, feedback_requested={feedback_requested}")
        logger.info(f"📝 Message preview: {message[:200]}...")
        logger.info(f"📁 Work artifacts: {len(work_artifacts)} files")
        
        # Get session ID
        captured_session_id = coder_session_capture.get_session_id()
        if captured_session_id:
            logger.info(f"📌 Captured Coder session ID: {captured_session_id}")
            if hasattr(orchestrator, 'coder_session_id'):
                orchestrator.coder_session_id = captured_session_id
            else:
                setattr(orchestrator, 'coder_session_id', captured_session_id)
        
        return {
            "success": True,
            "response": response_json,
            "attempts": attempts,
            "session_id": captured_session_id,
            "task_complete": task_complete,
            "artifacts": work_artifacts
        }
    else:
        logger.error(f"❌ Coder agent failed to return valid JSON after {max_retries} attempts")
        logger.error(f"Errors encountered: {errors}")
        
        # Fallback: Use raw result field if available
        if hasattr(execute_coder_agent, 'last_result'):
            logger.warning("⚠️ FALLBACK: Using raw 'result' field from JSONL")
            result_text = execute_coder_agent.last_result
            logger.info(f"📄 Raw result preview: {result_text[:500]}...")
            
            return {
                "success": False,
                "fallback": True,
                "raw_result": result_text,
                "errors": errors,
                "attempts": attempts,
                "session_id": coder_session_capture.get_session_id()
            }
        else:
            return {
                "success": False,
                "errors": errors,
                "attempts": attempts
            }


async def run_coder_agent_with_polling(orchestrator, session_id: str, enforce_json: bool = False) -> Dict[str, Any]:
    """
    Run the Coder agent with polling wrapper support.
    
    This function uses the CoderAgentPollingWrapper to enable session resumption
    and continuous polling for tasks from Redis. Optionally includes JSON enforcement.
    
    Args:
        orchestrator: The orchestrator instance with configs and workspace
        session_id: Session ID for this execution
        enforce_json: Whether to enable JSON validation and enforcement
        
    Returns:
        Coder execution result with metrics and session information
    """
    enforcement_msg = "with JSON enforcement" if enforce_json else "without JSON enforcement"
    logger.info(f"🤖 Starting ML Coder agent with polling support ({enforcement_msg})...")
    
    # Check if wrapper is initialized
    if not orchestrator.coder_wrapper:
        logger.error("Coder polling wrapper not initialized")
        return {"error": "Polling wrapper not initialized", "success": False}
    
    # Get Coder configuration - include agent section for agent_id and JSON enforcement
    coder_config = {
        'prompt': orchestrator.coder_config['prompt']['main'],
        'model': orchestrator.coder_config.get('model'),
        'hooks': orchestrator.coder_config.get('hooks', []),
        'agent': orchestrator.coder_config.get('agent', {}),  # Include agent section with agent_id
        'enforce_json': enforce_json  # Pass JSON enforcement flag to wrapper
    }
    
    # Run with polling wrapper
    try:
        # Run polling in a way that can be cancelled
        import asyncio
        
        async def run_polling():
            """Run polling with cancellation support."""
            try:
                # Run synchronous polling in executor to avoid blocking
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    None,
                    orchestrator.coder_wrapper.run_with_polling,
                    coder_config,
                    str(orchestrator.workspace),
                    orchestrator.verbose,
                    orchestrator.verbose
                )
                return result
            except asyncio.CancelledError:
                logger.info("Coder polling cancelled - stopping wrapper")
                orchestrator.coder_wrapper.stop()
                raise
        
        result = await run_polling()
        
        # Extract session ID if available
        if result.get('session_id'):
            orchestrator.coder_session_id = result['session_id']
            logger.info(f"📌 Coder agent session ID: {result['session_id']}")
        
        # Update optimization suggestions based on polling results
        if result.get('status') == 'completed':
            orchestrator.optimization_suggestions.append({
                "event": "coder_completed_with_polling",
                "timestamp": datetime.now().isoformat(),
                "poll_count": result.get('poll_count', 0),
                "duration": result.get('duration', 0)
            })
        
        return {
            "success": result.get('status') in ['completed', 'terminated'],
            "session_id": result.get('session_id'),
            "poll_count": result.get('poll_count', 0),
            "duration": result.get('duration', 0),
            "status": result.get('status')
        }
        
    except Exception as e:
        logger.error(f"❌ Coder execution with polling failed: {e}")
        return {"error": str(e), "success": False}


async def run_pe_agent_with_polling(orchestrator, session_id: str, coder_jsonl_path: str) -> Dict[str, Any]:
    """
    Run PE agent with polling wrapper support to review Coder's output.
    
    This function uses the PEAgentPollingWrapper to enable session resumption
    and continuous polling for optimization opportunities.
    
    Args:
        orchestrator: The orchestrator instance with configs and workspace
        session_id: Session ID for this execution
        coder_jsonl_path: Path to Coder's JSONL output file
    """
    logger.info("🤖 Starting ML Performance Engineering agent with polling support...")
    
    # Check if wrapper is initialized
    if not orchestrator.pe_wrapper:
        logger.error("PE polling wrapper not initialized")
        return
    
    # Build PE prompt from config components
    json_enforcement = orchestrator.pe_config['prompt']['json_enforcement']
    main_prompt = orchestrator.pe_config['prompt']['main']
    review_process = orchestrator.pe_config['prompt']['review_process'].format(
        coder_jsonl_path=coder_jsonl_path
    )
    
    # Create feedback file path for PE to write to - use agent_id
    pe_agent_id = orchestrator.pe_config.get('agent', {}).get('agent_id', f"pe_{session_id}")
    feedback_file = orchestrator.comm_dir / f"{pe_agent_id}_feedback.json"
    
    # Combine all parts of the PE prompt
    pe_prompt = f"""You are reviewing an ML implementation.

**CODER'S OUTPUT FILE:** {coder_jsonl_path}

{json_enforcement}

**INSTRUCTIONS:**
1. Read the JSONL file at {coder_jsonl_path} to understand what the Coder has implemented
2. Review the created files for optimization opportunities
3. Write your JSON feedback to: {feedback_file}
4. Then respond with the EXACT SAME JSON (do not try to edit the JSONL file)

**IMPORTANT:**
- DO NOT edit or append to the JSONL file
- Write your feedback JSON to {feedback_file} using the Write tool
- After writing the file, respond with the same JSON content

{main_prompt}

{review_process}"""
    
    # Get PE configuration - include agent section for agent_id
    pe_config = {
        'prompt': pe_prompt,
        'model': orchestrator.pe_config.get('model'),
        'agent': orchestrator.pe_config.get('agent', {})  # Include agent section with agent_id
    }
    
    # Run with polling wrapper
    try:
        # Run polling in a way that can be cancelled
        import asyncio
        
        async def run_polling():
            """Run polling with cancellation support."""
            try:
                # Run synchronous polling in executor to avoid blocking
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    None,
                    orchestrator.pe_wrapper.run_with_polling,
                    pe_config,
                    str(orchestrator.workspace),
                    orchestrator.verbose,
                    orchestrator.verbose
                )
                return result
            except asyncio.CancelledError:
                logger.info("PE polling cancelled - stopping wrapper")
                orchestrator.pe_wrapper.stop()
                raise
        
        result = await run_polling()
        
        # Extract session ID if available
        if result.get('session_id'):
            orchestrator.pe_session_id = result['session_id']
            logger.info(f"📌 PE agent session ID: {result['session_id']}")
        
        # Process feedback if PE completed successfully
        if result.get('status') == 'completed':
            # Check if PE wrote feedback to the feedback file
            if feedback_file.exists():
                logger.info(f"📄 Found PE feedback file: {feedback_file}")
                try:
                    with open(feedback_file, 'r') as f:
                        pe_feedback = json.load(f)
                    
                    if pe_feedback:
                        # Extract standard fields with defaults
                        feedback_type = pe_feedback.get('feedback_type')
                        message = pe_feedback.get('message')
                        category = pe_feedback.get('category', 'general')
                        priority = pe_feedback.get('priority', 'normal')
                        
                        logger.info(f"📊 PE feedback type: {feedback_type}")
                        logger.info(f"📈 Category: {category}, Priority: {priority}")
                        
                        # Log ALL fields provided by PE agent
                        all_fields = list(pe_feedback.keys())
                        standard_fields = ['feedback_type', 'message', 'category', 'priority']
                        extra_fields = [f for f in all_fields if f not in standard_fields]
                        if extra_fields:
                            logger.info(f"📋 Additional PE fields provided: {', '.join(extra_fields)}")
                        
                        if message:
                            logger.info(f"📝 PE message preview: {message[:200]}...")
                        
                        # Create hook-eligible task for feedback
                        if feedback_type and message:
                            orchestrator.feedback_count += 1
                            task_id = f"ml_feedback_{session_id}_{orchestrator.feedback_count}"
                            
                            # Create task data with ALL fields from PE feedback
                            task_data = pe_feedback.copy()  # Include ALL fields
                            
                            # Ensure required fields are present
                            task_data['message'] = message
                            task_data['category'] = category
                            task_data['feedback_type'] = feedback_type
                            task_data['priority'] = priority
                            
                            # Create the complete task structure
                            complete_task = {
                                "id": task_id,
                                "type": "pe_feedback",
                                "hook_eligible": True,
                                "data": task_data,  # Now includes ALL PE feedback fields
                                "priority": priority,
                                "timestamp": datetime.now().isoformat(),
                                "session_id": session_id
                            }
                            
                            # Push to Redis queue
                            try:
                                task_json = json.dumps(complete_task)
                                orchestrator.redis_client.client.lpush("coder_agent:tasks", task_json)
                                
                                logger.info(f"✅ Pushed hook-eligible task to Redis")
                                
                                orchestrator.optimization_suggestions.append({
                                    "feedback_num": orchestrator.feedback_count,
                                    "feedback_type": feedback_type,
                                    "category": category,
                                    "priority": priority,
                                    "timestamp": datetime.now().isoformat(),
                                    "with_polling": True
                                })
                            except Exception as e:
                                logger.error(f"❌ Failed to push task to Redis: {e}")
                        
                        # Log specific feedback types
                        if feedback_type == 'approved':
                            logger.info(f"✅ PE approved the ML implementation")
                        elif feedback_type == 'error':
                            logger.warning(f"❌ PE reported an error in the implementation")
                        elif feedback_type == 'continue':
                            logger.info(f"➡️ PE suggests continuing with modifications")
                    
                except Exception as e:
                    logger.error(f"❌ Failed to load feedback file: {e}")
        
        logger.info(f"PE agent polling completed with status: {result.get('status')}")
        
    except Exception as e:
        logger.error(f"❌ PE execution with polling failed: {e}")


def create_hook_eligible_task(
    orchestrator,
    session_id: str,
    feedback_data: dict,
    feedback_count: int
) -> bool:
    """
    Create a hook-eligible task in Redis for PE feedback.
    
    This function creates tasks that can be injected into the Coder agent
    via hook mechanism while it's polling for new tasks.
    
    Args:
        orchestrator: The orchestrator instance with redis_client
        session_id: Current session ID
        feedback_data: Dictionary containing feedback information
        feedback_count: Number of feedback items processed
        
    Returns:
        bool: True if task was created successfully, False otherwise
    """
    # Extract feedback components with defaults
    feedback_type = feedback_data.get('feedback_type', 'general')
    message = feedback_data.get('message', '')
    category = feedback_data.get('category', 'optimization')
    priority = feedback_data.get('priority', 'high')  # PE feedback is always high priority
    
    # Validate required fields
    if not feedback_type or not message:
        logger.warning(f"⚠️ Missing required fields for task creation: feedback_type={feedback_type}, message={bool(message)}")
        return False
    
    # Create task ID
    task_id = f"ml_feedback_{session_id}_{feedback_count}"
    
    # Log Redis queue status BEFORE creating task
    try:
        queue_length_before = orchestrator.redis_client.client.llen("coder_agent:tasks")
        logger.info(f"📊 Redis queue 'coder_agent:tasks' length BEFORE: {queue_length_before}")
    except Exception as e:
        logger.error(f"Failed to check queue length: {e}")
    
    # Create the complete task structure
    complete_task = {
        "id": task_id,
        "type": "pe_feedback",
        "hook_eligible": True,  # Boolean, not string - critical for hook injection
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
        orchestrator.redis_client.client.lpush("coder_agent:tasks", task_json)
        
        # Store task metadata
        orchestrator.redis_client.client.hset(f"task:{task_id}", mapping={
            "status": "queued",
            "created_at": datetime.now().isoformat(),
            "hook_eligible": "true",
            "feedback_type": feedback_type
        })
        
        logger.info(f"✅ [STAGE2] Created hook-eligible task in Redis")
        logger.info(f"   Task ID: {task_id}")
        logger.info(f"   Task structure: id={task_id}, hook_eligible=True (boolean)")
        logger.info(f"   Data fields: feedback_type={feedback_type}, priority={priority}")
        
        # Log queue status AFTER
        try:
            queue_length_after = orchestrator.redis_client.client.llen("coder_agent:tasks")
            logger.info(f"📊 Redis queue 'coder_agent:tasks' length AFTER: {queue_length_after}")
        except:
            pass
            
        return True
        
    except Exception as e:
        logger.error(f"❌ [STAGE2] Failed to create Redis task: {e}")
        return False