#!/usr/bin/env python3
"""
Claude CLI utilities based on tested patterns from examples.
All patterns verified to work with real Claude CLI.
"""

import os
import subprocess
import json
from typing import Dict, Any, Optional, Tuple, List
import time
import re
import logging
from pathlib import Path
import sys

# Import trimmer utilities
from core.trimmer_utils import JSONLTrimmer

logger = logging.getLogger(__name__)


class ClaudeExecutor:
    """Execute Claude CLI commands based on tested patterns."""
    
    def __init__(self, timeout: int = 600, max_retries: int = 3, 
                 enable_compaction: bool = True, 
                 compaction_threshold: int = 600_000,
                 preserve_lines: int = 50,
                 max_value_length: int = 2000):
        """Initialize Claude executor with configurable timeout and retries.
        
        Args:
            timeout: Command execution timeout in seconds
            max_retries: Maximum retry attempts
            enable_compaction: Enable automatic JSONL compaction/trimming
            compaction_threshold: Character threshold for trimming (default: 600k chars)
            preserve_lines: Number of lines to preserve at end (default: 50)
            max_value_length: Maximum length for JSON string values (default: 2000 chars)
        """
        self.timeout = timeout
        self.max_retries = max_retries
        self.enable_compaction = enable_compaction
        self.compaction_threshold = compaction_threshold
        self.preserve_lines = preserve_lines
        self.max_value_length = max_value_length
        
        # Initialize trimmer if compaction enabled
        if self.enable_compaction:
            self._trimmer = JSONLTrimmer(
                char_threshold=compaction_threshold,
                preserve_lines=preserve_lines,
                max_value_length=max_value_length
            )
        else:
            self._trimmer = None
            
        # Still load API key for backward compatibility
        self._api_key = None
        self._load_api_key()
    
    @staticmethod
    def extract_json_from_response(response_text: str) -> Optional[Dict[str, Any]]:
        """
        Extract JSON from Claude response.
        Pattern from multiple tested examples.
        Handles markdown code blocks and various JSON formats.
        """
        # Handle markdown code blocks
        if "```json" in response_text:
            json_match = re.search(r'```json\s*(.*?)\s*```', response_text, re.DOTALL)
            if json_match:
                try:
                    return json.loads(json_match.group(1))
                except:
                    pass
        
        # Try direct parse first
        try:
            return json.loads(response_text)
        except:
            pass
        
        # Try to find JSON block
        try:
            start = response_text.find('{')
            end = response_text.rfind('}')
            if start != -1 and end != -1:
                json_str = response_text[start:end+1]
                # Clean up common issues
                json_str = json_str.replace('\n', ' ')
                json_str = json_str.replace(',}', '}')
                json_str = json_str.replace(',]', ']')
                return json.loads(json_str)
        except:
            pass
        
        return None
    
    @staticmethod
    def extract_session_id(jsonl_output: str) -> Optional[str]:
        """
        Extract session ID from JSONL output.
        Based on pattern from examples/01_basic_json_extraction.py
        """
        for line in jsonl_output.strip().split('\n'):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                # Check for session ID in result
                if data.get('type') == 'result' and 'session_id' in data:
                    return data['session_id']
                # Also check in session.update messages
                if data.get('type') == 'session.update':
                    return data.get('session', {}).get('id')
            except json.JSONDecodeError:
                continue
        return None
    
    def _load_api_key(self):
        """Load API key from .env file for token counting - WITHOUT setting environment variable."""
        try:
            # Look in pe_coder_v2/.env first
            env_path = Path(__file__).parent / '.env'
            if env_path.exists():
                with open(env_path, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            if line.startswith('ANTHROPIC_API_KEY='):
                                self._api_key = line.split('=', 1)[1].strip()
                                logger.info("✅ Loaded ANTHROPIC_API_KEY from pe_coder_v2/.env (NOT set as env var)")
                                return
            
            # Fallback to parent .env if needed
            env_path = Path(__file__).parent.parent.parent / '.env'
            if env_path.exists():
                with open(env_path, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            # Check both old and new key names
                            if line.startswith('ANTHROPIC_API_KEY_TEMP=') or line.startswith('ANTHROPIC_API_KEY='):
                                self._api_key = line.split('=', 1)[1].strip()
                                logger.info("✅ Loaded API key from parent .env (NOT set as env var)")
                                return
            
            logger.warning("❌ ANTHROPIC_API_KEY not found in any .env file")
        except Exception as e:
            logger.warning(f"❌ Failed to load API key: {e}")
    
    def _find_jsonl_file(self, session_id: str) -> Optional[Path]:
        """Find JSONL file for a given session ID."""
        try:
            # Check standard Claude directory
            claude_dir = Path.home() / '.claude' / 'projects'
            if claude_dir.exists():
                # Search for the session file
                for project_dir in claude_dir.iterdir():
                    if project_dir.is_dir():
                        jsonl_path = project_dir / f"{session_id}.jsonl"
                        if jsonl_path.exists():
                            return jsonl_path
                        
                        # Check recently modified directories
                        import time
                        two_hours_ago = time.time() - (2 * 60 * 60)
                        if project_dir.stat().st_mtime > two_hours_ago:
                            jsonl_path = project_dir / f"{session_id}.jsonl"
                            if jsonl_path.exists():
                                return jsonl_path
            
            # Handle /tmp -> /private/tmp symlink on macOS
            if str(claude_dir).startswith('/tmp/'):
                real_path = str(claude_dir).replace('/tmp/', '/private/tmp/')
                return self._find_jsonl_file_in_path(Path(real_path), session_id)
                
        except Exception as e:
            logger.warning(f"Error finding JSONL file: {e}")
        
        return None
    
    def _find_jsonl_file_in_path(self, base_path: Path, session_id: str) -> Optional[Path]:
        """Helper to find JSONL file in a specific path."""
        if base_path.exists():
            for project_dir in base_path.iterdir():
                if project_dir.is_dir():
                    jsonl_path = project_dir / f"{session_id}.jsonl"
                    if jsonl_path.exists():
                        return jsonl_path
        return None
    
    def _count_tokens(self, jsonl_path: Path) -> Optional[int]:
        """Count tokens in JSONL file using count_tokens.py - WITHOUT setting env var."""
        if not self._api_key:
            logger.warning("No API key available for token counting")
            return None
            
        try:
            # Use count_tokens.py script
            count_script = Path(__file__).parent.parent.parent / 'count_tokens.py'
            if not count_script.exists():
                logger.warning(f"count_tokens.py not found at {count_script}")
                return None
                
            # Pass API key directly as argument - NEVER set as environment variable
            result = subprocess.run(
                ['python3', str(count_script), str(jsonl_path), '--api-key', self._api_key],
                capture_output=True,
                text=True
                # NO env parameter - keep environment clean
            )
            
            if result.returncode == 0:
                # Parse token count from output
                import re
                match = re.search(r'Total tokens:\s*(\d+)', result.stdout)
                if match:
                    return int(match.group(1))
            else:
                logger.warning(f"Token counting failed: {result.stderr}")
                
        except Exception as e:
            logger.warning(f"Error counting tokens: {e}")
            
        return None
    
    def _compact_jsonl(self, jsonl_path: Path) -> bool:
        """Compact JSONL file using compact_jsonl.py."""
        try:
            compact_script = Path(__file__).parent.parent.parent / 'compact_jsonl.py'
            if not compact_script.exists():
                logger.warning(f"compact_jsonl.py not found at {compact_script}")
                return False
                
            logger.info(f"🗜️ Compacting JSONL file: {jsonl_path}")
            
            result = subprocess.run(
                ['python3', str(compact_script), str(jsonl_path)],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0:
                logger.info("✅ JSONL file compacted successfully")
                return True
            else:
                logger.error(f"Compaction failed: {result.stderr}")
                return False
                
        except Exception as e:
            logger.error(f"Error compacting JSONL: {e}")
            return False
    
    def _check_and_trim_if_needed(self, session_id: str) -> None:
        """Check character count and trim JSONL if needed."""
        if not self.enable_compaction or not session_id or not self._trimmer:
            return
            
        try:
            # Use trimmer to find and trim if needed
            trimmed = self._trimmer.trim_session_if_needed(session_id)
            
            if not trimmed:
                # Either file not found or no trimming needed
                jsonl_path = self._trimmer.find_session_jsonl(session_id)
                if jsonl_path:
                    size = jsonl_path.stat().st_size
                    logger.info(f"📊 Session {session_id} JSONL size: {size:,} chars")
                else:
                    logger.debug(f"No JSONL file found for session {session_id}")
                    
        except Exception as e:
            logger.error(f"Error in JSONL trimming: {e}")
            # Don't fail the command if trimming fails
    
    def execute(self,
                prompt: str,
                session_id: Optional[str] = None,
                verbose: bool = True) -> Dict[str, Any]:
        """
        Simplified execute method that wraps execute_claude.
        Returns a dict with success, response, session_id, and error fields.
        """
        try:
            # Execute Claude
            extracted_json, all_lines, new_session_id = self.execute_claude(
                prompt=prompt,
                session_id=session_id,
                print_output=verbose
            )
            
            # Build response
            if extracted_json:
                return {
                    'success': True,
                    'response': json.dumps(extracted_json),
                    'session_id': new_session_id or session_id,
                    'error': None
                }
            else:
                # Try to extract from lines
                for line in all_lines:
                    try:
                        data = json.loads(line)
                        if data.get('type') == 'result':
                            return {
                                'success': True,
                                'response': data.get('result', ''),
                                'session_id': new_session_id or session_id,
                                'error': None
                            }
                    except:
                        continue
                
                return {
                    'success': False,
                    'response': None,
                    'session_id': new_session_id or session_id,
                    'error': 'No valid JSON response found'
                }
                
        except Exception as e:
            return {
                'success': False,
                'response': None,
                'session_id': session_id,
                'error': str(e)
            }
    
    def execute_claude(self,
                      prompt: str,
                      session_id: Optional[str] = None,
                      working_dir: str = None,
                      output_file: str = None,
                      hook_config: str = None,
                      print_output: bool = True,
                      prefill: Optional[str] = None,
                      no_compact: bool = False) -> Tuple[Optional[Dict[str, Any]], List[str], Optional[str]]:
        """
        Execute Claude CLI with streaming JSONL output.
        Based on patterns from 05_coder_agent_simple.py and others.
        
        Args:
            prompt: The prompt to send to Claude
            session_id: Optional session ID for resumption
            working_dir: Working directory for command execution
            output_file: File to write JSONL output to
            hook_config: Hook configuration file path
            print_output: Whether to print output to console
            prefill: Optional prefill text for JSON enforcement
            no_compact: Skip JSONL trimming even if enabled
        
        Returns: (extracted_json, all_lines, new_session_id)
        """
        # Build command
        cmd = [
            "claude",
            "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
            "--dangerously-skip-permissions"
        ]
        
        # Check and trim JSONL if resuming session (unless --no-compact)
        if session_id and self.enable_compaction and not no_compact:
            logger.info(f"🔍 Checking JSONL size for session {session_id}")
            self._check_and_trim_if_needed(session_id)
        elif session_id and no_compact:
            logger.info("⚠️ Skipping JSONL trimming (--no-compact flag)")
        
        # Add session resumption if provided
        if session_id:
            cmd.extend(["-r", session_id])
        
        # Add prefill if provided (for JSON enforcement)
        if prefill:
            cmd.extend(["--prefill", prefill])
        
        # Set up environment if hook config provided
        env = os.environ.copy()
        if hook_config:
            env['CLAUDE_HOOKS_CONFIG'] = hook_config
        
        # Execute
        try:
            # Open output file if specified
            output_handle = None
            if output_file:
                output_handle = open(output_file, 'w', buffering=1)
            
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=working_dir,
                env=env,
                bufsize=1  # Line buffered
            )
            
            result_text = None
            all_lines = []
            line_count = 0
            new_session_id = None
            
            # Stream output
            for line in iter(process.stdout.readline, ''):
                if not line:
                    break
                line = line.rstrip('\n')
                line_count += 1
                all_lines.append(line)
                
                # Write to file if specified
                if output_handle:
                    output_handle.write(line + '\n')
                    output_handle.flush()
                    os.fsync(output_handle.fileno())
                
                # Print if requested
                if print_output:
                    print(f"[LINE {line_count}]: {line}")
                
                # Try to extract result and session ID
                if line.strip():
                    try:
                        data = json.loads(line)
                        if data.get("type") == "result":
                            result_text = data.get("result", "")
                            # Extract session ID from result
                            if "session_id" in data:
                                new_session_id = data["session_id"]
                                if print_output:
                                    print(f">>> SESSION ID: {new_session_id}")
                            if print_output:
                                print(f">>> RESULT FOUND IN LINE {line_count} <<<")
                        elif data.get("type") == "session.update":
                            # Alternative session ID location
                            sid = data.get("session", {}).get("id")
                            if sid:
                                new_session_id = sid
                    except:
                        pass
            
            # Check stderr
            stderr_output = process.stderr.read()
            if stderr_output and print_output:
                print("\n--- STDERR OUTPUT ---")
                print(stderr_output)
                print("--- END STDERR ---\n")
            
            # Wait for process with timeout
            process.wait(timeout=self.timeout)
            
            # Close output file
            if output_handle:
                output_handle.close()
            
            # Extract JSON from result
            response_json = None
            if result_text:
                response_json = self.extract_json_from_response(result_text)
            
            return response_json, all_lines, new_session_id
            
        except subprocess.TimeoutExpired:
            if print_output:
                print(f"❌ Claude CLI timed out after {self.timeout} seconds")
            process.kill()
            return None, [], None
        except Exception as e:
            if print_output:
                print(f"❌ Error executing Claude: {e}")
            return None, [], None
    
    def execute_with_retry(self,
                          prompt: str,
                          session_id: Optional[str] = None,
                          working_dir: str = None,
                          output_file: str = None,
                          hook_config: str = None,
                          print_output: bool = True,
                          prefill: Optional[str] = None,
                          no_compact: bool = False) -> Tuple[Optional[Dict[str, Any]], List[str], Optional[str]]:
        """
        Execute Claude with retry mechanism and exponential backoff.
        """
        last_error = None
        for attempt in range(self.max_retries):
            try:
                if attempt > 0 and print_output:
                    print(f"\n🔄 Retry attempt {attempt + 1}/{self.max_retries}")
                
                result = self.execute_claude(
                    prompt=prompt,
                    session_id=session_id,
                    working_dir=working_dir,
                    output_file=output_file,
                    hook_config=hook_config,
                    print_output=print_output,
                    prefill=prefill,
                    no_compact=no_compact
                )
                
                # If we got a result, return it
                if result[0] is not None or result[2] is not None:
                    return result
                    
            except Exception as e:
                last_error = e
                if attempt < self.max_retries - 1:
                    wait_time = 2 ** attempt
                    if print_output:
                        print(f"⏳ Waiting {wait_time} seconds before retry...")
                    time.sleep(wait_time)
        
        if print_output:
            print(f"❌ All retry attempts failed. Last error: {last_error}")
        return None, [], None
    def execute_pe_agent(self,
                        working_dir: str,
                        session_id: Optional[str] = None,
                        print_output: bool = True) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Execute PE agent to review code.
        Based on pattern from 06b_pe_agent_review.py and others.
        Returns: (result_json, new_session_id)
        """
        prompt = """You are a Process Evaluation (PE) agent reviewing code.

**REQUIRED JSON FORMAT:**
{
  "feedback_type": "continue",
  "message": "your feedback for the Coder",
  "termination_signal": false,
  "is_error": false
}

**YOUR TASK:**
Review the code files in the current directory.
Look for bugs, issues, or improvements needed.
Provide specific, actionable feedback.

**RESPOND WITH VALID JSON ONLY.**"""
        
        if print_output:
            print("\n📝 PE AGENT REVIEWING CODE...")
            print("="*40)
        
        result, _, new_session = self.execute_claude(
            prompt=prompt,
            session_id=session_id,
            working_dir=working_dir,
            print_output=print_output
        )
        
        if result and print_output:
            print(f"✅ PE feedback received")
            print(f"   Message: {result.get('message', '')[:100]}...")
        
        return result, new_session
    
    def execute_coder_agent(self,
                           prompt: str,
                           working_dir: str,
                           session_id: Optional[str] = None,
                           hook_config: str = None,
                           output_file: str = None,
                           print_output: bool = True) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Execute Coder agent.
        Based on patterns from 05_coder_agent_simple.py and others.
        Returns: (result_json, new_session_id)
        """
        if print_output:
            print("\n📝 CODER AGENT WORKING...")
            print("="*40)
        
        result, _, new_session = self.execute_claude(
            prompt=prompt,
            session_id=session_id,
            working_dir=working_dir,
            output_file=output_file,
            hook_config=hook_config,
            print_output=print_output
        )
        
        if result and print_output:
            print(f"✅ Coder response received")
            if 'task_complete' in result:
                print(f"   Task complete: {result['task_complete']}")
            if 'message' in result:
                print(f"   Message: {result['message'][:100]}...")
        
        return result, new_session
        return result


class PromptBuilder:
    """Build prompts for Claude agents based on tested patterns."""
    
    @staticmethod
    def build_coder_prompt(task: str, json_format: Dict[str, Any] = None) -> str:
        """
        Build a Coder agent prompt.
        Based on patterns from tested examples.
        """
        if json_format is None:
            json_format = {
                "task_complete": "boolean",
                "message": "description of work done",
                "files_created": ["list of files"]
            }
        
        json_str = json.dumps(json_format, indent=2)
        
        return f"""You are a Coder agent working on a task.

**REQUIRED JSON FORMAT:**
{json_str}

**YOUR TASK:**
{task}

**RESPOND WITH VALID JSON ONLY.**"""
    
    @staticmethod
    def build_pe_prompt(review_target: str = "code files in the current directory") -> str:
        """
        Build a PE agent prompt.
        Based on patterns from tested examples.
        """
        return f"""You are a Process Evaluation (PE) agent reviewing code.

**REQUIRED JSON FORMAT:**
{{
  "feedback_type": "continue",
  "message": "your feedback for the Coder",
  "termination_signal": false,
  "is_error": false
}}

**YOUR TASK:**
Review {review_target}.
Look for bugs, issues, or improvements needed.
Provide specific, actionable feedback.

**RESPOND WITH VALID JSON ONLY.**"""


class SessionManager:
    """Manage Claude CLI sessions with persistence support."""
    
    def __init__(self):
        """Initialize session manager."""
        self.sessions = {}
        self.current_session = None
    
    def save_session(self, session_id: str, metadata: Dict[str, Any] = None) -> None:
        """Save session with optional metadata."""
        self.sessions[session_id] = {
            "id": session_id,
            "created_at": time.time(),
            "metadata": metadata or {}
        }
        self.current_session = session_id
    
    def get_session(self, session_id: str = None) -> Optional[Dict[str, Any]]:
        """Get session by ID or current session."""
        sid = session_id or self.current_session
        return self.sessions.get(sid) if sid else None
    
    def update_session(self, old_id: str, new_id: str) -> bool:
        """Update session ID when it changes."""
        if old_id in self.sessions:
            session_data = self.sessions.pop(old_id)
            session_data["id"] = new_id
            session_data["updated_at"] = time.time()
            self.sessions[new_id] = session_data
            if self.current_session == old_id:
                self.current_session = new_id
            return True
        return False
    
    def clear_sessions(self) -> None:
        """Clear all sessions."""
        self.sessions.clear()
        self.current_session = None


class JSONEnforcer:
    """Enforce JSON responses with retry mechanism."""
    
    WARNINGS = [
        "Invalid JSON format. Please respond with valid JSON only.",
        "SECOND WARNING: You must provide valid JSON format. Fix it now.",
        "FINAL WARNING: Respond with ONLY valid JSON or the task will fail."
    ]
    
    def __init__(self, claude_executor: ClaudeExecutor = None):
        """Initialize JSON enforcer."""
        self.executor = claude_executor or ClaudeExecutor()
    
    def get_json_response(self,
                         prompt: str,
                         required_keys: List[str],
                         session_id: Optional[str] = None,
                         working_dir: str = None,
                         max_attempts: int = 3) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Get JSON response with enforcement and validation.
        Returns: (json_data, session_id)
        """
        current_prompt = prompt
        current_session = session_id
        
        for attempt in range(max_attempts):
            # Add warning if this is a retry
            if attempt > 0:
                warning = self.WARNINGS[min(attempt - 1, len(self.WARNINGS) - 1)]
                current_prompt = f"{prompt}\n\n{warning}"
                print(f"\n⚠️ Retry {attempt}/{max_attempts}: {warning}")
            
            # Execute Claude
            result, _, new_session = self.executor.execute_claude(
                prompt=current_prompt,
                session_id=current_session,
                working_dir=working_dir,
                print_output=True
            )
            
            # Update session
            if new_session:
                current_session = new_session
            
            # Validate response
            if result and self._validate_keys(result, required_keys):
                print(f"✅ Valid JSON with required keys: {required_keys}")
                return result, current_session
            
            if not result:
                print(f"❌ No JSON extracted from response")
            else:
                missing = [k for k in required_keys if k not in result]
                print(f"❌ Missing required keys: {missing}")
        
        print(f"❌ Failed to get valid JSON after {max_attempts} attempts")
        return None, current_session
    
    def _validate_keys(self, data: Dict[str, Any], required_keys: List[str]) -> bool:
        """Validate that all required keys are present."""
        return all(key in data for key in required_keys)