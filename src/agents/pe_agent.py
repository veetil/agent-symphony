#!/usr/bin/env python3
"""
PE Agent - Reviews Coder work and controls termination
Based on tested patterns from examples/06_pe_agent_review.py
"""

import json
import logging
from typing import Dict, Any, Optional, Tuple, List
from pathlib import Path
import os
import sys

# Import from core modules
from core.claude_utils import ClaudeExecutor
from core.redis_utils import RedisClient
from core.task_manager import TaskManager
from models.task import Task

class PEAgent:
    """PE agent that reviews work and controls workflow termination."""
    
    # Required JSON keys for PE responses
    REQUIRED_KEYS = [
        'feedback_type',
        'message', 
        'termination_signal',
        'is_error'
    ]
    
    # PE prompt template
    SYSTEM_PROMPT = """You are a Process Evaluation (PE) agent reviewing Coder work. You MUST respond with valid JSON in the exact format specified below.

**CRITICAL REQUIREMENTS:**
- ALL responses MUST be valid JSON
- ALL required keys MUST be present
- termination_signal is a boolean that controls workflow termination
- Invalid JSON will trigger up to 3 retry attempts

**REQUIRED JSON FORMAT:**
{
  "feedback_type": "continue" | "feedback" | "complete" | "error",
  "message": "string - specific feedback on the work",
  "termination_signal": boolean,
  "is_error": boolean
}

**FIELD REQUIREMENTS:**
- feedback_type: Must be one of: "continue", "feedback", "complete", "error"
- message: Provide specific, actionable feedback
- termination_signal: Set to true ONLY when work is satisfactory and workflow should end
- is_error: Set to true if there are critical errors

**TERMINATION LOGIC:**
- Set termination_signal=true when work meets all requirements
- Set termination_signal=false when work needs revision
- Your termination_signal controls whether the workflow continues or ends
"""
    
    def __init__(
        self,
        redis_client: RedisClient,
        task_manager: TaskManager,
        claude_executor: Optional[ClaudeExecutor] = None,
        workspace: str = "/tmp/coder_workspace"
    ):
        self.redis = redis_client
        self.task_manager = task_manager
        self.claude = claude_executor or ClaudeExecutor()
        self.workspace = workspace
        self.logger = logging.getLogger(__name__)
        
        # Setup logging
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
    
    def extract_json_from_response(self, response_text: str) -> Optional[Dict[str, Any]]:
        """
        Extract JSON from PE agent response.
        Handles both direct JSON and text with embedded JSON.
        """
        # Try to find JSON between first { and last }
        try:
            start = response_text.find('{')
            end = response_text.rfind('}')
            if start != -1 and end != -1:
                json_str = response_text[start:end+1]
                # Clean up common issues
                json_str = json_str.replace('\n', ' ')
                json_str = json_str.replace(',}', '}')  # Remove trailing commas
                json_str = json_str.replace(',]', ']')
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass
        
        # Try direct parse as fallback
        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            return None
    
    def validate_pe_response(self, response: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate PE agent JSON response against required schema.
        Returns (is_valid, list_of_errors)
        """
        errors = []
        
        # Check required keys
        for key in self.REQUIRED_KEYS:
            if key not in response:
                errors.append(f"Missing required key: {key}")
        
        # Validate feedback_type
        if "feedback_type" in response:
            valid_types = ["continue", "feedback", "complete", "error"]
            if response["feedback_type"] not in valid_types:
                errors.append(f"Invalid feedback_type: {response['feedback_type']}. Must be one of: {valid_types}")
        
        # Validate boolean fields
        boolean_fields = ["termination_signal", "is_error"]
        for field in boolean_fields:
            if field in response and not isinstance(response[field], bool):
                errors.append(f"{field} must be a boolean, got: {type(response[field]).__name__}")
        
        return len(errors) == 0, errors
    
    def get_json_response_with_retry(self, prompt: str, session_id: Optional[str] = None, max_retries: int = 3) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get JSON response from Claude with retry logic.
        Returns (response_json, session_id)
        """
        for attempt in range(1, max_retries + 1):
            print(f"\n{'='*60}")
            print(f"PE Agent Execution Attempt {attempt}/{max_retries}")
            print(f"{'='*60}")
            
            # Add retry warning to prompt if not first attempt
            current_prompt = prompt
            if attempt > 1:
                scary_messages = [
                    "\n\n**FIRST RETRY - YOU FAILED TO PROVIDE VALID JSON**\nYou MUST provide valid JSON in the EXACT format specified. NO natural language, ONLY the JSON object. This is MANDATORY. Fix it NOW.",
                    "\n\n**SECOND RETRY - DEADLY SERIOUS WARNING**\nYou have FAILED TWICE to provide valid JSON. This is your LAST CHANCE. You MUST provide ONLY a valid JSON object with ALL required keys. NO explanations, NO text, JUST JSON. FAILURE IS NOT AN OPTION.",
                    "\n\n**FINAL WARNING - SYSTEM TERMINATION IMMINENT**\nYou have FAILED THREE TIMES. The system WILL TERMINATE if you fail again. You MUST provide VALID JSON NOW. No exceptions, no excuses. RESPOND WITH VALID JSON ONLY."
                ]
                current_prompt = prompt + scary_messages[min(attempt - 2, 2)]
            
            # Execute Claude CLI
            print(f"Sending prompt to Claude...")
            print(f"Session ID: {session_id}")
            
            result = self.claude.execute(current_prompt, session_id)
            
            if not result['success']:
                print(f"❌ Failed to get response from Claude: {result.get('error')}")
                continue
            
            response_text = result.get('response', '')
            new_session_id = result.get('session_id', session_id)
            
            # Print full response
            print("\n" + "="*60)
            print("FULL CLAUDE RESPONSE:")
            print("="*60)
            print(response_text)
            print("="*60)
            
            # Extract JSON
            response_json = self.extract_json_from_response(response_text)
            
            if not response_json:
                print(f"❌ Failed to extract JSON from response")
                continue
            
            # Validate response
            is_valid, errors = self.validate_pe_response(response_json)
            
            if is_valid:
                print(f"✅ Valid PE response received")
                return response_json, new_session_id
            else:
                print(f"❌ Invalid PE response:")
                for error in errors:
                    print(f"  - {error}")
        
        print(f"❌ Failed to get valid response after {max_retries} attempts")
        return None, session_id
    
    def process_task(self, task: Task) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Process a PE review task.
        Returns (response_json, session_id)
        """
        self.logger.info(f"Processing PE task {task.id}")
        print(f"\n{'='*60}")
        print(f"PROCESSING PE TASK: {task.id}")
        print(f"{'='*60}")
        
        # Build review prompt
        prompt = self._build_prompt(task)
        
        # Get JSON response with enforcement
        response_json, session_id = self.get_json_response_with_retry(
            prompt,
            task.session_id
        )
        
        if response_json:
            # Update termination signal
            if response_json.get('termination_signal'):
                self.redis.set_global('PE_TERMINATION_SIGNAL', 'true')
                self.logger.info("PE termination signal set to TRUE")
                print("✅ PE TERMINATION SIGNAL SET TO TRUE")
            else:
                self.redis.set_global('PE_TERMINATION_SIGNAL', 'false')
                self.logger.info("PE termination signal set to FALSE")
                print("✅ PE TERMINATION SIGNAL SET TO FALSE")
            
            # Save review result
            self._save_review(task.id, response_json)
            
            # Complete task
            self.task_manager.complete_task(task.id, response_json)
            
            # Check for workflow termination
            self._check_termination(response_json)
            
            # Create feedback task if needed
            if response_json.get('feedback_type') == 'feedback' and not response_json.get('termination_signal'):
                self._create_feedback_task(response_json)
            
            return response_json, session_id
        
        return None, session_id
    
    def _build_prompt(self, task: Task) -> str:
        """Build review prompt for PE agent."""
        task_data = task.data
        
        # Determine feedback type
        feedback_type = task_data.get('feedback_type', 'END_TASK_FEEDBACK')
        task_complete = task_data.get('task_complete', False)
        
        # Base prompt with system instructions
        prompt = f"{self.SYSTEM_PROMPT}\n\n"
        
        if feedback_type == "MID_WORK_FEEDBACK":
            prompt += "**YOUR TASK - MID-WORK REVIEW:**\n"
            prompt += "The Coder agent is requesting feedback while STILL WORKING on the task.\n\n"
        else:
            prompt += "**YOUR TASK - FINAL TASK REVIEW:**\n"
            prompt += "The Coder has COMPLETED the task and is requesting FINAL APPROVAL.\n\n"
        
        # Add Coder work to review
        if 'coder_work' in task_data:
            coder_work = task_data['coder_work']
            prompt += "CODER WORK TO REVIEW:\n"
            prompt += f"Task Complete: {coder_work.get('task_complete', False)}\n"
            prompt += f"Message: {coder_work.get('message', 'No message')}\n"
            prompt += f"Artifacts: {coder_work.get('work_artifacts', [])}\n"
            prompt += f"Feedback Incorporated: {coder_work.get('feedback_incorporated', False)}\n"
            prompt += f"Feedback Requested: {coder_work.get('feedback_requested', False)}\n\n"
        
        # Add any JSONL file path if available
        if 'jsonl_file_path' in task_data:
            prompt += f"Coder's output stream is available in JSONL file: {task_data['jsonl_file_path']}\n\n"
        
        # Load artifacts if available
        if 'coder_task_id' in task_data:
            artifacts = self._load_artifacts(task_data['coder_task_id'])
            if artifacts:
                prompt += f"ARTIFACTS CONTENT:\n{json.dumps(artifacts, indent=2)}\n\n"
        
        # Add specific instructions based on feedback type
        if feedback_type == "MID_WORK_FEEDBACK":
            prompt += "**INSTRUCTIONS FOR MID-WORK REVIEW:**\n"
            prompt += "- Use 'continue' if work is progressing well and Coder should continue\n"
            prompt += "- Use 'feedback' if you have SPECIFIC suggestions for improvement\n"
            prompt += "- Use 'complete' if you want to stop reviewing but Coder should continue working\n"
            prompt += "- Use 'error' if there are CRITICAL issues that need immediate attention\n"
            prompt += "- Set termination_signal=false (Coder is still working)\n\n"
        else:
            prompt += "**INSTRUCTIONS FOR FINAL TASK REVIEW:**\n"
            prompt += "- Use 'continue' if more work is needed (rare for completed tasks)\n"
            prompt += "- Use 'feedback' if you have suggestions for final improvements\n"
            prompt += "- Use 'complete' if work is satisfactory and should TERMINATE the workflow\n"
            prompt += "- Use 'error' if there are CRITICAL issues requiring fixes\n"
            prompt += "- Set termination_signal=true ONLY if work is complete and satisfactory\n\n"
        
        prompt += "RESPOND WITH VALID JSON ONLY."
        
        return prompt
    
    def _load_artifacts(self, coder_task_id: str) -> Optional[Dict[str, Any]]:
        """Load Coder artifacts for review."""
        artifact_file = f"{self.workspace}/artifacts/{coder_task_id}_artifacts.json"
        if os.path.exists(artifact_file):
            with open(artifact_file, 'r') as f:
                return json.load(f)
        return None
    
    def _save_review(self, task_id: str, response: Dict[str, Any]):
        """Save PE review to workspace."""
        review_file = f"{self.workspace}/reviews/{task_id}_review.json"
        os.makedirs(os.path.dirname(review_file), exist_ok=True)
        
        with open(review_file, 'w') as f:
            json.dump({
                'task_id': task_id,
                'termination_signal': response.get('termination_signal'),
                'feedback_type': response.get('feedback_type'),
                'message': response.get('message'),
                'is_error': response.get('is_error')
            }, f, indent=2)
        
        self.logger.info(f"Saved review for task {task_id} to {review_file}")
        print(f"✅ Saved review to: {review_file}")
    
    def _check_termination(self, response: Dict[str, Any]):
        """Check if workflow should terminate."""
        if response.get('termination_signal'):
            # Check if Coder also marked task complete
            coder_complete = self.redis.get_global('CODER_TASK_COMPLETE') == 'true'
            
            if coder_complete:
                self.redis.set_global('WORKFLOW_TERMINATED', 'true')
                self.logger.info("WORKFLOW TERMINATED - Both conditions met")
                print("\n" + "="*60)
                print("🛑 WORKFLOW TERMINATED - Both conditions met:")
                print("  ✅ PE termination signal = true")
                print("  ✅ Coder task complete = true")
                print("="*60)
            else:
                self.logger.info("PE approved but Coder task not complete")
                print("⚠️ PE approved but Coder task not complete")
    
    def _create_feedback_task(self, pe_response: Dict[str, Any]):
        """Create a new Coder task with PE feedback."""
        feedback_task = self.task_manager.create_task(
            task_type='CODER_TASK',
            task_data={
                'feedback': pe_response.get('message'),
                'feedback_type': pe_response.get('feedback_type'),
                'prompt': 'Continue working and incorporate the PE feedback'
            }
        )
        self.logger.info(f"Created feedback task {feedback_task.id}")
        print(f"✅ Created feedback task for Coder: {feedback_task.id}")
    
    def monitor_code_files(self, directory: str = None) -> Optional[Dict[str, Any]]:
        """
        Proactively monitor code files for review.
        Returns PE assessment if files found.
        """
        if directory is None:
            directory = self.workspace
        
        print(f"\n{'='*60}")
        print(f"PROACTIVE MONITORING: {directory}")
        print(f"{'='*60}")
        
        # Look for code files
        code_files = []
        for ext in ['.py', '.js', '.ts', '.java', '.cpp', '.c', '.go', '.rs']:
            for file_path in Path(directory).rglob(f'*{ext}'):
                code_files.append(str(file_path))
        
        if not code_files:
            print("No code files found to monitor")
            return None
        
        print(f"Found {len(code_files)} code files:")
        for f in code_files[:5]:  # Show first 5
            print(f"  - {f}")
        if len(code_files) > 5:
            print(f"  ... and {len(code_files) - 5} more")
        
        # Build proactive review prompt
        prompt = f"{self.SYSTEM_PROMPT}\n\n"
        prompt += "**PROACTIVE CODE REVIEW:**\n"
        prompt += "You are proactively monitoring the following code files:\n\n"
        
        for file_path in code_files[:3]:  # Review first 3 files
            if os.path.exists(file_path):
                with open(file_path, 'r') as f:
                    content = f.read()[:500]  # First 500 chars
                    prompt += f"File: {file_path}\n"
                    prompt += f"Content preview:\n{content}\n...\n\n"
        
        prompt += "Please review these files and provide feedback.\n"
        prompt += "Set termination_signal=false unless work is complete.\n"
        prompt += "RESPOND WITH VALID JSON ONLY."
        
        # Get PE assessment
        response_json, _ = self.get_json_response_with_retry(prompt)
        
        if response_json:
            print(f"✅ Proactive review completed:")
            print(f"  Feedback type: {response_json.get('feedback_type')}")
            print(f"  Message: {response_json.get('message')}")
            
            # Update termination signal
            if response_json.get('termination_signal'):
                self.redis.set_global('PE_TERMINATION_SIGNAL', 'true')
            
            return response_json
        
        return None
    
    def run(self):
        """Run PE agent in continuous loop."""
        self.logger.info("PE agent started")
        print("\n" + "="*60)
        print("PE AGENT STARTED")
        print("Waiting for PE_TASK items...")
        print("Press Ctrl+C to stop")
        print("="*60)
        
        while True:
            try:
                # Check for workflow termination
                if self.redis.get_global('WORKFLOW_TERMINATED') == 'true':
                    self.logger.info("Workflow terminated - PE agent stopping")
                    print("\n🛑 Workflow terminated - PE agent stopping")
                    break
                
                # Prioritize hook-eligible tasks
                task = self.task_manager.get_hook_eligible_task()
                
                if task:
                    print(f"\n✅ Got hook-eligible task: {task.id}")
                else:
                    # Get regular task (with timeout)
                    task = self.task_manager.get_next_task(timeout=5)
                    if task:
                        print(f"\n✅ Got regular task: {task.id}")
                
                if task and task.type == 'PE_TASK':
                    # Process PE task
                    response, session_id = self.process_task(task)
                    
                    if response:
                        self.logger.info(f"PE review completed: {response.get('feedback_type')}")
                        print(f"\n✅ PE REVIEW COMPLETED:")
                        print(f"  Feedback type: {response.get('feedback_type')}")
                        print(f"  Termination signal: {response.get('termination_signal')}")
                        print(f"  Message: {response.get('message')}")
                
            except KeyboardInterrupt:
                self.logger.info("PE agent stopped by user")
                print("\n⚠️ PE agent stopped by user")
                break
            except Exception as e:
                self.logger.error(f"Error in PE agent: {e}")
                print(f"\n❌ Error in PE agent: {e}")
                continue


if __name__ == "__main__":
    """Quick test of PE agent."""
    print("Testing PE Agent module...")
    
    # Initialize components
    redis_client = RedisClient()
    task_manager = TaskManager(redis_client)
    pe_agent = PEAgent(redis_client, task_manager)
    
    print("✅ PE Agent initialized successfully")
    print(f"  Required keys: {pe_agent.REQUIRED_KEYS}")
    print(f"  Workspace: {pe_agent.workspace}")