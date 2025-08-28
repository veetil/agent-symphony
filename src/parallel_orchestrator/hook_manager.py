#!/usr/bin/env python3
"""
hook_manager.py - Hook script creation and Claude settings management
Extracted from parallel_agents_ml.py lines 264-464
"""

import os
import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def create_hook_script(workspace: Path, redis_client) -> str:
    """
    Create the PreToolUse hook script for ML optimization feedback injection.
    From lines 264-420 of original file.
    
    This hook:
    1. Intercepts tool use by the Coder agent
    2. Checks Redis queue for PE feedback
    3. Injects feedback by exiting with code 2
    
    CRITICAL DETAILS:
    - Must use exact same Redis DB as orchestrator (15)
    - Must check hook_eligible as boolean True
    - Must exit(2) to inject, exit(0) to allow
    - Must handle errors gracefully without crashing
    
    Returns:
        Path to the created hook script
    """
    logger.info("🪝 Creating ML optimization hook script...")
    
    # Hooks directory for Claude's PreToolUse hook
    # Must be in .claude/hooks/ for Claude to recognize it
    hooks_dir = workspace / ".claude" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    
    script_path = hooks_dir / "pretooluse_ml_hook.py"
    
    # Get Redis config from our actual connection - CRITICAL: Must match!
    # BUG FIX: Was using DB 0, but RedisClient uses DB 15
    redis_host = redis_client.connection.host
    redis_port = redis_client.connection.port
    redis_db = redis_client.connection.db  # This will be 15 from RedisClient default
    
    # Create the hook script with proper Redis configuration
    script_content = f'''#!/usr/bin/env python3
"""PreToolUse hook for ML optimization feedback injection."""

import os
import sys
import json
import redis
from datetime import datetime
from pathlib import Path

# Redis configuration - MUST match orchestrator's connection!
# BUG FIX: Was DB 0, now correctly uses DB {redis_db}
REDIS_HOST = '{redis_host}'
REDIS_PORT = {redis_port}
REDIS_DB = {redis_db}  # CRITICAL: Must be 15 to match RedisClient default
HOOK_QUEUE_KEY = "coder_agent:tasks"
LOG_FILE = Path("{workspace}/ml_hooks.log")
FEEDBACK_STATS_FILE = Path("{workspace}/feedback_stats.json")

def log_message(msg):
    """Log hook activity for debugging."""
    with open(LOG_FILE, 'a') as f:
        f.write(f"{{datetime.now().isoformat()}} - {{msg}}\\n")

def update_feedback_stats(feedback_type, priority):
    """Track feedback statistics for analysis."""
    stats = {{"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}}
    if FEEDBACK_STATS_FILE.exists():
        with open(FEEDBACK_STATS_FILE, 'r') as f:
            stats = json.load(f)
    
    stats["total"] += 1
    stats[priority] = stats.get(priority, 0) + 1
    
    with open(FEEDBACK_STATS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

try:
    # Read hook input from stdin - Claude sends tool info here
    hook_input = json.load(sys.stdin)
    tool_name = hook_input.get("tool_name", "")
    
    # Connect to Redis - MUST use correct DB number!
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, decode_responses=True)
    
    # Check for hook-eligible ML optimization feedback
    # BRPOP removes and returns the rightmost element
    task_json = r.brpop(HOOK_QUEUE_KEY, timeout=1)
    
    if task_json:
        _, task_str = task_json
        task = json.loads(task_str)
        
        # CRITICAL: Check hook_eligible as boolean, not string!
        # BUG FIX: Was checking string "true", now checks boolean True
        if task.get('hook_eligible') == True:  # Must be boolean True
            # Extract feedback data from task structure
            task_data = task.get("data", {{}})
            if isinstance(task_data, str):
                try:
                    task_data = json.loads(task_data)
                except:
                    task_data = {{"message": task_data}}
            
            # Extract feedback components
            pe_message = task_data.get("message", "No feedback")
            priority = task.get("priority", "normal")
            category = task_data.get("category", "general")
            feedback_type = task_data.get("feedback_type", "continue")
            
            # Extract additional fields provided by PE agent
            research_insights = task_data.get("research_insights", [])
            optimization_suggestions = task_data.get("optimization_suggestions", [])
            benchmark_targets = task_data.get("benchmark_targets", {{}})
            termination_signal = task_data.get("termination_signal", False)
            is_error = task_data.get("is_error", False)
            
            # Log the injection for debugging
            log_message(f"Injecting {{feedback_type}} feedback (category: {{category}}, priority: {{priority}}): {{pe_message[:100]}}...")
            update_feedback_stats(category, priority)
            
            # Update task status in Redis for tracking
            task_id = task.get('id')
            if task_id:
                r.hset(f"task:{{task_id}}", "status", "injected")
                r.hset(f"task:{{task_id}}", "injected_at", datetime.now().isoformat())
                r.hset(f"task:{{task_id}}", "tool_blocked", tool_name)
                r.hset(f"task:{{task_id}}", "feedback_type", feedback_type)
            
            # Format feedback header based on feedback type and priority
            # Different types get different visual indicators
            if feedback_type == "error":
                feedback_header = f"\\n{{'='*60}}\\n❌ ERROR DETECTED BY PE AGENT\\n"
            elif feedback_type == "optimization":
                if priority == "critical":
                    feedback_header = f"\\n{{'='*60}}\\n🚨 CRITICAL PERFORMANCE ISSUE\\n"
                elif priority == "high":
                    feedback_header = f"\\n{{'='*60}}\\n⚠️ HIGH PRIORITY OPTIMIZATION\\n"
                else:
                    feedback_header = f"\\n{{'='*60}}\\n🔧 ML OPTIMIZATION FEEDBACK\\n"
            elif feedback_type == "approved":
                feedback_header = f"\\n{{'='*60}}\\n✅ PE AGENT APPROVAL\\n"
            elif feedback_type == "continue":
                feedback_header = f"\\n{{'='*60}}\\n➡️ PE AGENT FEEDBACK\\n"
            else:
                feedback_header = f"\\n{{'='*60}}\\n📝 PE AGENT FEEDBACK\\n"
            
            feedback_footer = f"\\n{{'='*60}}"
            
            # Format the complete feedback message with ALL fields
            formatted_feedback = f"{{feedback_header}}Type: {{feedback_type.upper()}}\\nCategory: {{category.upper()}}\\nPriority: {{priority.upper()}}\\n\\n{{pe_message}}"
            
            # Include research insights if provided
            if research_insights:
                formatted_feedback += "\\n\\n📚 RESEARCH INSIGHTS:"
                for idx, insight in enumerate(research_insights, 1):
                    formatted_feedback += f"\\n{{idx}}. {{insight}}"
            
            # Include optimization suggestions if provided
            if optimization_suggestions:
                formatted_feedback += "\\n\\n💡 OPTIMIZATION SUGGESTIONS:"
                for idx, suggestion in enumerate(optimization_suggestions, 1):
                    formatted_feedback += f"\\n{{idx}}. {{suggestion}}"
            
            # Include benchmark targets if provided
            if benchmark_targets:
                formatted_feedback += "\\n\\n🎯 BENCHMARK TARGETS:"
                for key, value in benchmark_targets.items():
                    formatted_feedback += f"\\n- {{key}}: {{value}}"
            
            # Add termination signal info if relevant
            if termination_signal:
                formatted_feedback += "\\n\\n✅ PE TERMINATION SIGNAL: Task approved for completion"
            
            # Find and add any unrecognized fields as JSON
            recognized_fields = {{
                'message', 'priority', 'category', 'feedback_type',
                'research_insights', 'optimization_suggestions', 'benchmark_targets',
                'termination_signal', 'is_error'
            }}
            unrecognized = {{k: v for k, v in task_data.items() if k not in recognized_fields}}
            
            if unrecognized:
                formatted_feedback += "\\n\\n📋 ADDITIONAL FIELDS:\\n```json\\n"
                formatted_feedback += json.dumps(unrecognized, indent=2)
                formatted_feedback += "\\n```"
            
            formatted_feedback += feedback_footer
            
            # CRITICAL: Exit code 2 blocks tool and sends feedback to Claude
            # The feedback appears as an error message to the Coder agent
            print(formatted_feedback, file=sys.stderr)
            sys.exit(2)  # Block tool execution and inject feedback
        else:
            # Not hook-eligible, return to queue for other consumers
            r.lpush(HOOK_QUEUE_KEY, task_str)
            log_message("Task not hook_eligible, returned to queue")
    
except Exception as e:
    # Log errors but don't crash - allow tool to proceed
    log_message(f"Hook error: {{e}}")
    # Don't block tool execution on errors
    pass

# Allow tool execution if no feedback to inject
sys.exit(0)
'''
    
    script_path.write_text(script_content)
    script_path.chmod(0o755)  # Make executable
    
    logger.info(f"✅ Created ML optimization hook script: {script_path}")
    return str(script_path)


def create_coder_hook_script(workspace: Path, redis_client) -> str:
    """
    Create the Coder-specific PreToolUse hook script with environment filtering.
    
    This hook:
    1. Checks for CLAUDE_AGENT_TYPE=coder environment variable
    2. Exits early if not a coder agent
    3. Intercepts tool use by the Coder agent
    4. Checks Redis queue for PE feedback
    5. Injects feedback by exiting with code 2
    
    Returns:
        Path to the created hook script
    """
    logger.info("🪝 Creating Coder-specific hook script...")
    
    # Hooks directory for Claude's PreToolUse hook
    hooks_dir = workspace / ".claude" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    
    script_path = hooks_dir / "coder_hook.py"
    
    # Get Redis config from our actual connection
    redis_host = redis_client.connection.host
    redis_port = redis_client.connection.port
    redis_db = redis_client.connection.db  # This will be 15 from RedisClient default
    
    # Create the hook script with environment filtering
    script_content = f'''#!/usr/bin/env python3
"""Coder Agent specific hook for ML optimization feedback injection."""

import os
import sys
import json
import redis
from datetime import datetime
from pathlib import Path

# Check agent type - exit early if not a coder agent
agent_type = os.environ.get('CLAUDE_AGENT_TYPE', '')
if agent_type != 'coder':
    sys.exit(0)  # Not for coder agent, exit silently

# Redis configuration - MUST match orchestrator's connection!
REDIS_HOST = '{redis_host}'
REDIS_PORT = {redis_port}
REDIS_DB = {redis_db}  # CRITICAL: Must be 15 to match RedisClient default
HOOK_QUEUE_KEY = "coder_agent:tasks"  # Coder-specific queue
LOG_FILE = Path("{workspace}/coder_hooks.log")
FEEDBACK_STATS_FILE = Path("{workspace}/coder_feedback_stats.json")

def log_message(msg):
    """Log hook activity for debugging."""
    with open(LOG_FILE, 'a') as f:
        f.write(f"{{datetime.now().isoformat()}} - [CODER] {{msg}}\\n")

def update_feedback_stats(feedback_type, priority):
    """Track feedback statistics for analysis."""
    stats = {{"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0}}
    if FEEDBACK_STATS_FILE.exists():
        with open(FEEDBACK_STATS_FILE, 'r') as f:
            stats = json.load(f)
    
    stats["total"] += 1
    stats[priority] = stats.get(priority, 0) + 1
    
    with open(FEEDBACK_STATS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

try:
    # Read hook input from stdin - Claude sends tool info here
    hook_input = json.load(sys.stdin)
    tool_name = hook_input.get("tool_name", "")
    
    # Connect to Redis - MUST use correct DB number!
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, decode_responses=True)
    
    # Check for hook-eligible ML optimization feedback
    task_json = r.brpop(HOOK_QUEUE_KEY, timeout=1)
    
    if task_json:
        _, task_str = task_json
        task = json.loads(task_str)
        
        # CRITICAL: Check hook_eligible as boolean, not string!
        if task.get('hook_eligible') == True:  # Must be boolean True
            # Extract feedback data from task structure
            task_data = task.get("data", {{}})
            if isinstance(task_data, str):
                try:
                    task_data = json.loads(task_data)
                except:
                    task_data = {{"message": task_data}}
            
            # Extract feedback components
            pe_message = task_data.get("message", "No feedback")
            priority = task.get("priority", "normal")
            category = task_data.get("category", "general")
            feedback_type = task_data.get("feedback_type", "continue")
            
            # Extract additional fields provided by PE agent
            research_insights = task_data.get("research_insights", [])
            optimization_suggestions = task_data.get("optimization_suggestions", [])
            benchmark_targets = task_data.get("benchmark_targets", {{}})
            termination_signal = task_data.get("termination_signal", False)
            is_error = task_data.get("is_error", False)
            
            # Log the injection for debugging
            log_message(f"Injecting {{feedback_type}} feedback (category: {{category}}, priority: {{priority}}): {{pe_message[:100]}}...")
            update_feedback_stats(category, priority)
            
            # Update task status in Redis for tracking
            task_id = task.get('id')
            if task_id:
                r.hset(f"task:{{task_id}}", "status", "injected")
                r.hset(f"task:{{task_id}}", "injected_at", datetime.now().isoformat())
                r.hset(f"task:{{task_id}}", "tool_blocked", tool_name)
                r.hset(f"task:{{task_id}}", "feedback_type", feedback_type)
            
            # Format feedback header based on feedback type and priority
            if feedback_type == "error":
                feedback_header = f"\\n{{'='*60}}\\n❌ ERROR DETECTED BY PE AGENT\\n"
            elif feedback_type == "optimization":
                if priority == "critical":
                    feedback_header = f"\\n{{'='*60}}\\n🚨 CRITICAL PERFORMANCE ISSUE\\n"
                elif priority == "high":
                    feedback_header = f"\\n{{'='*60}}\\n⚠️ HIGH PRIORITY OPTIMIZATION\\n"
                else:
                    feedback_header = f"\\n{{'='*60}}\\n🔧 ML OPTIMIZATION FEEDBACK\\n"
            elif feedback_type == "approved":
                feedback_header = f"\\n{{'='*60}}\\n✅ PE AGENT APPROVAL\\n"
            elif feedback_type == "continue":
                feedback_header = f"\\n{{'='*60}}\\n➡️ PE AGENT FEEDBACK\\n"
            else:
                feedback_header = f"\\n{{'='*60}}\\n📝 PE AGENT FEEDBACK\\n"
            
            feedback_footer = f"\\n{{'='*60}}"
            
            # Format the complete feedback message with ALL fields
            formatted_feedback = f"{{feedback_header}}Type: {{feedback_type.upper()}}\\nCategory: {{category.upper()}}\\nPriority: {{priority.upper()}}\\n\\n{{pe_message}}"
            
            # Include research insights if provided
            if research_insights:
                formatted_feedback += "\\n\\n📚 RESEARCH INSIGHTS:"
                for idx, insight in enumerate(research_insights, 1):
                    formatted_feedback += f"\\n{{idx}}. {{insight}}"
            
            # Include optimization suggestions if provided
            if optimization_suggestions:
                formatted_feedback += "\\n\\n💡 OPTIMIZATION SUGGESTIONS:"
                for idx, suggestion in enumerate(optimization_suggestions, 1):
                    formatted_feedback += f"\\n{{idx}}. {{suggestion}}"
            
            # Include benchmark targets if provided
            if benchmark_targets:
                formatted_feedback += "\\n\\n🎯 BENCHMARK TARGETS:"
                for key, value in benchmark_targets.items():
                    formatted_feedback += f"\\n- {{key}}: {{value}}"
            
            # Add termination signal info if relevant
            if termination_signal:
                formatted_feedback += "\\n\\n✅ PE TERMINATION SIGNAL: Task approved for completion"
            
            # Find and add any unrecognized fields as JSON
            recognized_fields = {{
                'message', 'priority', 'category', 'feedback_type',
                'research_insights', 'optimization_suggestions', 'benchmark_targets',
                'termination_signal', 'is_error'
            }}
            unrecognized = {{k: v for k, v in task_data.items() if k not in recognized_fields}}
            
            if unrecognized:
                formatted_feedback += "\\n\\n📋 ADDITIONAL FIELDS:\\n```json\\n"
                formatted_feedback += json.dumps(unrecognized, indent=2)
                formatted_feedback += "\\n```"
            
            formatted_feedback += feedback_footer
            
            # CRITICAL: Exit code 2 blocks tool and sends feedback to Claude
            print(formatted_feedback, file=sys.stderr)
            sys.exit(2)  # Block tool execution and inject feedback
        else:
            # Not hook-eligible, return to queue for other consumers
            r.lpush(HOOK_QUEUE_KEY, task_str)
            log_message("Task not hook_eligible, returned to queue")
    
except Exception as e:
    # Log errors but don't crash - allow tool to proceed
    log_message(f"Hook error: {{e}}")
    pass

# Allow tool execution if no feedback to inject
sys.exit(0)
'''
    
    script_path.write_text(script_content)
    script_path.chmod(0o755)  # Make executable
    
    logger.info(f"✅ Created Coder hook script: {script_path}")
    return str(script_path)


def create_pe_hook_script(workspace: Path, redis_client) -> str:
    """
    Create the PE-specific PreToolUse hook script with environment filtering.
    
    This hook:
    1. Checks for CLAUDE_AGENT_TYPE=pe environment variable
    2. Exits early if not a PE agent
    3. Checks for high-priority coder feedback requests
    4. Injects them as urgent tasks that interrupt current PE activity
    
    Returns:
        Path to the created hook script
    """
    logger.info("🪝 Creating PE-specific hook script...")
    
    # Hooks directory for Claude's PreToolUse hook
    hooks_dir = workspace / ".claude" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    
    script_path = hooks_dir / "pe_hook.py"
    
    # Get Redis config from our actual connection
    redis_host = redis_client.connection.host
    redis_port = redis_client.connection.port
    redis_db = redis_client.connection.db  # This will be 15 from RedisClient default
    
    # Create the hook script with environment filtering
    script_content = f'''#!/usr/bin/env python3
"""PE Agent specific hook for high-priority Coder feedback injection."""

import os
import sys
import json
import redis
from datetime import datetime
from pathlib import Path

# Check agent type - exit early if not a PE agent
agent_type = os.environ.get('CLAUDE_AGENT_TYPE', '')
if agent_type != 'pe':
    sys.exit(0)  # Not for PE agent, exit silently

# Redis configuration - MUST match orchestrator's connection!
REDIS_HOST = '{redis_host}'
REDIS_PORT = {redis_port}
REDIS_DB = {redis_db}  # CRITICAL: Must be 15 to match RedisClient default
HOOK_QUEUE_KEY = "pe_agent:tasks"  # PE-specific queue for coder review tasks
LOG_FILE = Path("{workspace}/pe_hooks.log")
FEEDBACK_STATS_FILE = Path("{workspace}/pe_feedback_stats.json")

def log_message(msg):
    """Log hook activity for debugging."""
    with open(LOG_FILE, 'a') as f:
        f.write(f"{{datetime.now().isoformat()}} - [PE-HOOK] {{msg}}\\n")

def update_feedback_stats(task_type, priority):
    """Track feedback statistics for analysis."""
    stats = {{"total": 0, "critical": 0, "high": 0, "medium": 0, "low": 0, "coder_reviews": 0}}
    if FEEDBACK_STATS_FILE.exists():
        with open(FEEDBACK_STATS_FILE, 'r') as f:
            stats = json.load(f)
    
    stats["total"] += 1
    stats[priority] = stats.get(priority, 0) + 1
    if task_type == "coder_review":
        stats["coder_reviews"] += 1
    
    with open(FEEDBACK_STATS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

try:
    # Read hook input from stdin - Claude sends tool info here
    hook_input = json.load(sys.stdin)
    tool_name = hook_input.get("tool_name", "")
    
    log_message(f"PE hook triggered for tool: {{tool_name}}")
    
    # Connect to Redis - MUST use correct DB number!
    r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB, decode_responses=True)
    
    # Check for hook-eligible tasks in PE queue (coder feedback requests)
    task_json = r.brpop(HOOK_QUEUE_KEY, timeout=1)
    
    if task_json:
        _, task_str = task_json
        task = json.loads(task_str)
        
        # CRITICAL: Check hook_eligible as boolean AND check for coder_review type
        if task.get('hook_eligible') == True and task.get('type') == 'coder_review':
            # This is a high-priority Coder feedback request
            task_id = task.get('id')
            priority = task.get("priority", "high")  # Coder reviews are always high priority
            message = task.get("message", "")
            
            # Extract task data for context
            task_data = task.get("data", {{}})
            coder_session_id = task_data.get("coder_session_id", "unknown")
            task_complete = task_data.get("task_complete", False)
            feedback_requested = task_data.get("feedback_requested", True)
            feedback_incorporated = task_data.get("feedback_incorporated", False)
            work_artifacts = task_data.get("work_artifacts", [])
            workspace_path = task_data.get("workspace", "")
            
            # Log the injection for debugging
            log_message(f"Injecting HIGH PRIORITY coder review task: {{task_id}}")
            log_message(f"  - Coder session: {{coder_session_id}}")
            log_message(f"  - Task complete: {{task_complete}}")
            log_message(f"  - Priority: {{priority}}")
            update_feedback_stats("coder_review", priority)
            
            # Update task status in Redis for tracking
            if task_id:
                r.hset(f"task:{{task_id}}", "status", "injected")
                r.hset(f"task:{{task_id}}", "injected_at", datetime.now().isoformat())
                r.hset(f"task:{{task_id}}", "tool_blocked", tool_name)
                r.hset(f"task:{{task_id}}", "injection_type", "high_priority_hook")
            
            # Format as HIGH PRIORITY message that interrupts current PE activity
            formatted_feedback = f"""
{{'='*70}}
🚨 **HIGH PRIORITY HOOK TASK** 🚨
{{'='*70}}

The Coder agent has requested immediate feedback.
Please SUSPEND your current activity and respond to this high-priority request.

**Task Details:**
- Task ID: {{task_id}}
- Coder Session: {{coder_session_id}}
- Task Complete: {{task_complete}}
- Feedback Requested: {{feedback_requested}}
- Feedback Incorporated: {{feedback_incorporated}}
- Priority: {{priority.upper()}}

**Work Artifacts:**
{{', '.join(work_artifacts) if work_artifacts else 'None specified'}}
{{f"Location: {{workspace_path}}" if workspace_path else ""}}

{{'='*70}}
**CODER'S FEEDBACK REQUEST:**
{{'='*70}}

{{message}}

{{'='*70}}
**IMPORTANT:** This is a hook-injected high-priority task. Please:
1. Immediately review the Coder's request above
2. Provide your feedback using the standard JSON format
3. After completing this review, you may resume your previous activity
{{'='*70}}
"""
            
            # Find and add any unrecognized fields from task_data as JSON
            recognized_coder_fields = {{
                'coder_session_id', 'task_complete', 'feedback_requested',
                'feedback_incorporated', 'work_artifacts', 'workspace', 
                'message'
            }}
            unrecognized = {{k: v for k, v in task_data.items() if k not in recognized_coder_fields}}
            
            if unrecognized:
                formatted_feedback += "\\n\\n📋 ADDITIONAL FIELDS:\\n```json\\n"
                formatted_feedback += json.dumps(unrecognized, indent=2)
                formatted_feedback += "\\n```\\n"
            
            # CRITICAL: Exit code 2 blocks tool and sends feedback to Claude
            print(formatted_feedback, file=sys.stderr)
            sys.exit(2)  # Block tool execution and inject feedback
            
        else:
            # Not a coder_review or not hook-eligible, return to queue for polling
            r.lpush(HOOK_QUEUE_KEY, task_str)
            log_message(f"Task not eligible for hook injection (type={{task.get('type')}}, hook_eligible={{task.get('hook_eligible')}}), returned to queue")
    
except Exception as e:
    # Log errors but don't crash - allow tool to proceed
    log_message(f"Hook error: {{e}}")
    import traceback
    log_message(f"Traceback: {{traceback.format_exc()}}")
    pass

# Allow tool execution if no feedback to inject
sys.exit(0)
'''
    
    script_path.write_text(script_content)
    script_path.chmod(0o755)  # Make executable
    
    logger.info(f"✅ Created PE hook script: {script_path}")
    return str(script_path)


def create_claude_settings(workspace: Path, hook_scripts=None) -> bool:
    """
    Create .claude/settings.json with hook configuration.
    
    This tells Claude to run our hook scripts before tool use.
    Supports both single hook script (string) for backward compatibility
    and multiple hooks (list) for agent-specific hooks.
    
    Args:
        workspace: Workspace directory path
        hook_scripts: Can be:
            - None: Creates default coder and PE hooks
            - str: Single hook script path (backward compatibility)
            - list: Multiple hook script paths
        
    Returns:
        True if settings created successfully
    """
    logger.info("⚙️ Creating Claude settings for ML project...")
    
    settings_dir = workspace / ".claude"
    settings_dir.mkdir(exist_ok=True)
    
    # Handle different input types
    if hook_scripts is None:
        # Default to both coder and PE hooks
        hook_scripts = [
            ".claude/hooks/coder_hook.py",
            ".claude/hooks/pe_hook.py"
        ]
    elif isinstance(hook_scripts, str):
        # Single hook script (backward compatibility)
        hook_scripts = [hook_scripts]
    elif not isinstance(hook_scripts, list):
        # Ensure it's a list
        hook_scripts = list(hook_scripts)
    
    # Build PreToolUse hooks array
    hooks_array = []
    for hook_script in hook_scripts:
        # Use absolute path to avoid "file not found" errors
        if os.path.isabs(hook_script):
            absolute_hook = hook_script
        else:
            # Convert relative path to absolute path
            absolute_hook = os.path.abspath(os.path.join(workspace, hook_script))
        
        # Resolve any symlinks (important for macOS /tmp -> /private/tmp)
        absolute_hook = os.path.realpath(absolute_hook)
        
        # Verify the hook file exists
        if not os.path.exists(absolute_hook):
            logger.error(f"⚠️ Hook script does not exist: {absolute_hook}")
            # Continue anyway to not break the setup
            
        hooks_array.append({
            "type": "command",
            "command": f"python {absolute_hook}"
        })
    
    # Claude settings structure for hooks - using the correct format with matcher
    settings = {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": ".*",  # Apply to all tools
                    "hooks": hooks_array
                }
            ]
        }
    }
    
    settings_file = settings_dir / "settings.json"
    settings_file.write_text(json.dumps(settings, indent=2))
    
    logger.info(f"✅ Created settings with {len(hooks_array)} hooks: {settings_file}")
    for i, hook in enumerate(hooks_array):
        logger.info(f"   Hook {i+1}: {hook['command']}")
    return True