#!/usr/bin/env python3
"""
Coder Agent - Executes coding tasks with JSON responses
Based on tested patterns from examples/05_coder_agent_simple.py
"""

import json
import logging
import subprocess
import tempfile
import os
import re
from typing import Dict, Any, Optional, Tuple, List
from pathlib import Path
from datetime import datetime
import sys

# Import from core modules
from core.redis_utils import RedisClient
from core.task_manager import TaskManager
from core.claude_utils import ClaudeExecutor
from models.task import Task
from core.hooks import HookManager

class CoderAgent:
    """Coder agent that executes tasks and produces JSON responses."""
    
    # Required JSON keys for Coder responses
    REQUIRED_KEYS = [
        'task_complete',
        'feedback_incorporated', 
        'feedback_requested',
        'message',
        'work_artifacts'
    ]
    
    # Coder prompt template
    SYSTEM_PROMPT = """You are a Coder agent in a two-agent coordination system. You MUST respond with valid JSON in the exact format specified below.

**CRITICAL REQUIREMENTS:**
- ALL responses MUST be valid JSON
- ALL required keys MUST be present
- ALL boolean values MUST be actual booleans (true/false), not strings
- Invalid JSON will trigger up to 3 retry attempts with increasingly scary warnings

**REQUIRED JSON FORMAT:**
{
  "task_complete": boolean,
  "feedback_incorporated": boolean,
  "feedback_requested": boolean,
  "message": "string - your work output AND feedback request",
  "work_artifacts": ["array of files/outputs you created or modified"]
}

**FIELD REQUIREMENTS:**
- task_complete: Set to true ONLY when your assigned task is fully finished
- feedback_incorporated: Set to true when you have addressed all PE feedback (true if no feedback provided)
- feedback_requested: MUST ALWAYS be true - this is MANDATORY
- message: Include ALL work details AND specific feedback request
- work_artifacts: List any files you create or modify

**IMPORTANT:**
- You MUST set feedback_requested=true (always required)
- You MUST set feedback_incorporated=true (only after addressing ALL feedback)
- Even if task is 100% complete, you MUST request approval to end task
"""
    
    def __init__(
        self,
        redis_client: Optional[RedisClient] = None,
        task_manager: Optional[TaskManager] = None,
        claude_executor: Optional[ClaudeExecutor] = None,
        workspace: str = "/tmp/coder_workspace",
        verbose: bool = True
    ):
        """Initialize Coder Agent."""
        self.redis = redis_client or RedisClient()
        self.task_manager = task_manager or TaskManager(self.redis)
        self.claude = claude_executor or ClaudeExecutor()
        self.hook_manager = HookManager(self.redis)
        self.workspace = Path(workspace)
        self.verbose = verbose
        self.logger = logging.getLogger(__name__)
        
        # Setup logging
        if self.verbose:
            logging.basicConfig(
                level=logging.DEBUG,
                format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
        
        # Ensure workspace exists
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / "artifacts").mkdir(exist_ok=True)
        
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"CODER AGENT INITIALIZED")
            print(f"{'='*80}")
            print(f"✅ Workspace: {self.workspace}")
            print(f"✅ Redis connected: {self.redis.ping()}")
            print(f"✅ Task Manager ready")
            print(f"✅ Claude Executor ready")
            print(f"{'='*80}\n")
    
    def extract_json_from_response(self, text: str) -> Optional[Dict]:
        """Extract JSON from Claude's response text."""
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"JSON EXTRACTION ATTEMPT")
            print(f"{'='*80}")
            print(f"Input text length: {len(text)} characters")
            print(f"First 200 chars: {text[:200]}...")
        
        # Find first { and last }
        first_brace = text.find('{')
        last_brace = text.rfind('}')
        
        if self.verbose:
            print(f"First brace position: {first_brace}")
            print(f"Last brace position: {last_brace}")
        
        if first_brace != -1 and last_brace != -1:
            json_str = text[first_brace:last_brace + 1]
            
            if self.verbose:
                print(f"Extracted JSON string: {json_str[:500]}...")
            
            try:
                result = json.loads(json_str)
                if self.verbose:
                    print(f"✅ Successfully parsed JSON!")
                    print(f"Parsed object: {json.dumps(result, indent=2)}")
                return result
            except json.JSONDecodeError as e:
                if self.verbose:
                    print(f"❌ Initial JSON parse failed: {e}")
                    print(f"Attempting to fix common issues...")
                
                # Handle edge cases like trailing commas
                json_str = re.sub(r',\s*}', '}', json_str)
                json_str = re.sub(r',\s*]', ']', json_str)
                
                try:
                    result = json.loads(json_str)
                    if self.verbose:
                        print(f"✅ Successfully parsed fixed JSON!")
                        print(f"Parsed object: {json.dumps(result, indent=2)}")
                    return result
                except Exception as e2:
                    if self.verbose:
                        print(f"❌ Fixed JSON parse also failed: {e2}")
                    return None
        
        if self.verbose:
            print(f"❌ No valid JSON found in response")
        return None
    
    def validate_coder_json_schema(self, response: Dict) -> Tuple[bool, List[str]]:
        """Validate Coder Agent JSON response against required schema."""
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"SCHEMA VALIDATION")
            print(f"{'='*80}")
            print(f"Validating response: {json.dumps(response, indent=2)}")
        
        errors = []
        
        # Check required fields
        if self.verbose:
            print(f"\nChecking required fields...")
        
        for field in self.REQUIRED_KEYS:
            if field not in response:
                errors.append(f"Missing required field: {field}")
                if self.verbose:
                    print(f"  ❌ Missing: {field}")
            else:
                if self.verbose:
                    print(f"  ✅ Present: {field} = {response[field]}")
        
        # Boolean validations
        boolean_fields = [
            "task_complete",
            "feedback_incorporated",
            "feedback_requested"
        ]
        
        if self.verbose:
            print(f"\nValidating boolean fields...")
        
        for field in boolean_fields:
            if field in response:
                if not isinstance(response[field], bool):
                    error = f"Field '{field}' must be boolean, got {type(response[field]).__name__}"
                    errors.append(error)
                    if self.verbose:
                        print(f"  ❌ {error}")
                else:
                    if self.verbose:
                        print(f"  ✅ {field} is boolean: {response[field]}")
        
        # work_artifacts must be array
        if self.verbose:
            print(f"\nValidating work_artifacts...")
        
        if "work_artifacts" in response:
            if not isinstance(response["work_artifacts"], list):
                error = f"Field 'work_artifacts' must be array, got {type(response['work_artifacts']).__name__}"
                errors.append(error)
                if self.verbose:
                    print(f"  ❌ {error}")
            else:
                if self.verbose:
                    print(f"  ✅ work_artifacts is array with {len(response['work_artifacts'])} items")
        
        is_valid = len(errors) == 0
        
        if self.verbose:
            print(f"\n{'='*40}")
            print(f"Validation result: {'✅ VALID' if is_valid else '❌ INVALID'}")
            if errors:
                print(f"Errors found: {len(errors)}")
                for error in errors:
                    print(f"  - {error}")
            print(f"{'='*40}")
        
        return is_valid, errors
    
    def process_task(self, task: Task, retry_count: int = 0) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Process a Coder task.
        Returns (response_json, session_id)
        """
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"PROCESSING CODER TASK - ATTEMPT {retry_count + 1}/3")
            print(f"{'='*80}")
            print(f"Task ID: {task.id}")
            print(f"Task Type: {task.type}")
            print(f"Session ID: {task.session_id}")
            print(f"Task Data: {json.dumps(task.data, indent=2)}")
        
        # Build prompt
        prompt = self._build_prompt(task, retry_count)
        
        # Execute with Claude
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"EXECUTING CLAUDE CLI")
            print(f"{'='*80}")
            print(f"Session ID: {task.session_id or 'NEW SESSION'}")
        
        result = self.claude.execute(
            prompt=prompt,
            session_id=task.session_id,
            verbose=self.verbose
        )
        
        if not result['success']:
            if self.verbose:
                print(f"❌ Claude execution failed: {result.get('error', 'Unknown error')}")
            return None, task.session_id
        
        # Extract JSON from response
        response_text = result.get('response', '')
        response_json = self.extract_json_from_response(response_text)
        
        if not response_json:
            if self.verbose:
                print(f"❌ Failed to extract JSON from response")
            
            # Retry if under limit
            if retry_count < 2:
                if self.verbose:
                    print(f"⚠️ Retrying with warning level {retry_count + 1}")
                return self.process_task(task, retry_count + 1)
            else:
                if self.verbose:
                    print(f"❌ Max retries exhausted")
                return None, result.get('session_id')
        
        # Validate schema
        is_valid, errors = self.validate_coder_json_schema(response_json)
        
        if not is_valid:
            if self.verbose:
                print(f"❌ Invalid JSON schema: {'; '.join(errors)}")
            
            # Retry if under limit
            if retry_count < 2:
                if self.verbose:
                    print(f"⚠️ Retrying with warning level {retry_count + 1}")
                return self.process_task(task, retry_count + 1)
            else:
                if self.verbose:
                    print(f"❌ Max retries exhausted")
                return None, result.get('session_id')
        
        # Validate mandatory fields
        if not response_json.get('feedback_requested'):
            if self.verbose:
                print(f"❌ ERROR: feedback_requested must be true")
            return None, result.get('session_id')
        
        # Update global state if task complete
        if response_json.get('task_complete'):
            self.redis.set_global('CODER_TASK_COMPLETE', 'true')
            if self.verbose:
                print(f"✅ Coder task marked as complete")
                print(f"✅ Set CODER_TASK_COMPLETE flag to true")
        
        # Save work artifacts
        self._save_artifacts(task.id, response_json)
        
        # Complete task with result
        self.task_manager.complete_task(task.id, response_json)
        
        if self.verbose:
            print(f"\n✅ Valid Coder Agent response received!")
            print(f"Session ID: {result.get('session_id', 'unknown')}")
        
        return response_json, result.get('session_id')
    
    def _build_prompt(self, task: Task, retry_count: int = 0) -> str:
        """Build prompt for Coder agent."""
        task_data = task.data
        
        # Base prompt with system instructions
        prompt = f"{self.SYSTEM_PROMPT}\n\n"
        
        # Add retry warnings if needed
        if retry_count > 0:
            warning_levels = [
                "",
                "\n⚠️ FIRST WARNING: Your previous response was invalid. You MUST respond with valid JSON containing ALL required fields.",
                "\n🔴 SECOND WARNING: This is your LAST CHANCE. If you don't provide valid JSON with ALL required fields, the task will FAIL COMPLETELY."
            ]
            
            if retry_count < len(warning_levels):
                prompt = warning_levels[retry_count] + "\n\n" + prompt
        
        # Add task description
        if 'prompt' in task_data:
            prompt += f"TASK ASSIGNMENT: {task_data['prompt']}\n\n"
        elif 'message' in task_data:
            prompt += f"TASK ASSIGNMENT: {task_data['message']}\n\n"
        
        # Add PE feedback if present (check for hooks)
        feedback = self.hook_manager.get_hook_data(task.id, 'pe_feedback')
        if feedback:
            prompt += f"PE FEEDBACK TO INCORPORATE:\n{feedback}\n\n"
            prompt += "You MUST incorporate this feedback and continue working on the original task.\n\n"
        elif 'feedback' in task_data:
            prompt += f"PE FEEDBACK TO INCORPORATE:\n{task_data['feedback']}\n\n"
            prompt += "You MUST incorporate this feedback and continue working on the original task.\n\n"
        
        # Add workspace info
        prompt += f"WORKSPACE: {self.workspace}\n"
        prompt += "You can create files in the workspace/artifacts directory.\n\n"
        
        prompt += "RESPOND WITH VALID JSON ONLY."
        
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"FULL PROMPT TO CLAUDE")
            print(f"{'='*80}")
            print(prompt)
            print(f"{'='*80}\n")
        
        return prompt
    
    def _save_artifacts(self, task_id: str, response: Dict[str, Any]):
        """Save work artifacts to workspace."""
        artifacts = response.get('work_artifacts', [])
        if artifacts:
            # Save artifact list
            artifact_file = self.workspace / "artifacts" / f"{task_id}_artifacts.json"
            with open(artifact_file, 'w') as f:
                json.dump({
                    'task_id': task_id,
                    'artifacts': artifacts,
                    'message': response.get('message', '')
                }, f, indent=2)
            
            if self.verbose:
                print(f"✅ Saved {len(artifacts)} artifacts for task {task_id}")
                print(f"   Location: {artifact_file}")
    
    def run(self, single_task: bool = False):
        """
        Run Coder agent in continuous loop.
        
        Args:
            single_task: If True, process only one task and return
        """
        if self.verbose:
            print(f"\n{'='*80}")
            print(f"CODER AGENT STARTED")
            print(f"{'='*80}")
            print(f"Mode: {'Single Task' if single_task else 'Continuous Loop'}")
            print(f"Waiting for CODER_TASK items...")
            print(f"{'='*80}\n")
        
        while True:
            try:
                # Get next task
                if self.verbose:
                    print(f"\n⏳ Waiting for next CODER_TASK...")
                
                task = self.task_manager.get_next_task(timeout=5 if single_task else 600)
                
                if task and task.type == 'CODER_TASK':
                    if self.verbose:
                        print(f"\n✅ Got CODER_TASK: {task.id}")
                    
                    # Process Coder task
                    response, session_id = self.process_task(task)
                    
                    if response:
                        # Create PE review task
                        pe_task = self.task_manager.create_task(
                            task_type='PE_TASK',
                            task_data={
                                'coder_work': response,
                                'coder_task_id': task.id,
                                'original_task': task.data.get('prompt', task.data.get('message', ''))
                            },
                            session_id=session_id,
                            parent_task_id=task.id
                        )
                        
                        if self.verbose:
                            print(f"✅ Created PE review task: {pe_task.id}")
                    
                    if single_task:
                        if self.verbose:
                            print(f"\n✅ Single task completed, exiting")
                        break
                
                elif not task and single_task:
                    if self.verbose:
                        print(f"\n⏱️ No task received in timeout, exiting")
                    break
                
            except KeyboardInterrupt:
                if self.verbose:
                    print(f"\n⚠️ Coder agent stopped by user")
                break
            except Exception as e:
                self.logger.error(f"Error in Coder agent: {e}")
                if self.verbose:
                    print(f"\n❌ Error in Coder agent: {e}")
                if single_task:
                    break
                continue


def main():
    """Run Coder agent standalone."""
    print(f"\n{'='*80}")
    print(f"🚀 CODER AGENT RUNNER")
    print(f"{'='*80}")
    
    # Initialize components
    redis_client = RedisClient()
    task_manager = TaskManager(redis_client)
    claude_executor = ClaudeExecutor()
    
    # Create and run Coder agent
    agent = CoderAgent(
        redis_client=redis_client,
        task_manager=task_manager,
        claude_executor=claude_executor,
        verbose=True
    )
    
    print("Starting Coder agent...")
    print("Press Ctrl+C to stop")
    
    try:
        agent.run(single_task=False)
    except KeyboardInterrupt:
        print("\n✅ Coder agent stopped")


if __name__ == "__main__":
    main()