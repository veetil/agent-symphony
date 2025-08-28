#!/usr/bin/env python3
"""
JSON Enforcer Module - Strict JSON validation with retry mechanism

This module provides JSON enforcement for agent responses with:
- 3-retry mechanism with escalating warnings
- Schema validation for both Coder and PE agents
- "DEADLY FEROCIOUS" warning messages for final attempts
- Required keys validation
"""

import json
import logging
from typing import Dict, Any, Optional, List, Tuple
from dataclasses import dataclass


@dataclass
class JSONSchema:
    """Schema definition for JSON validation."""
    required_keys: List[str]
    optional_keys: List[str] = None
    agent_type: str = "Generic"
    
    def validate(self, data: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate data against schema.
        Returns (is_valid, list_of_errors)
        """
        errors = []
        
        # Check required keys
        for key in self.required_keys:
            if key not in data:
                errors.append(f"Missing required key: '{key}'")
        
        # Check data types for known keys
        if "task_complete" in data and not isinstance(data.get("task_complete"), bool):
            errors.append("'task_complete' must be a boolean")
        
        if "termination_signal" in data and not isinstance(data.get("termination_signal"), bool):
            errors.append("'termination_signal' must be a boolean")
            
        if "work_artifacts" in data and not isinstance(data.get("work_artifacts"), list):
            errors.append("'work_artifacts' must be a list")
        
        return len(errors) == 0, errors


# Predefined schemas for agents
CODER_SCHEMA = JSONSchema(
    required_keys=[
        "task_complete",
        "feedback_incorporated", 
        "feedback_requested",
        "message",
        "work_artifacts"
    ],
    agent_type="Coder"
)

PE_SCHEMA = JSONSchema(
    required_keys=[
        "feedback_type",
        "message",
        "termination_signal",
        "is_error"
    ],
    optional_keys=[
        "termination_reason",  # Only needed when termination_signal is true
        "error_reason"         # Only needed when is_error is true
    ],
    agent_type="PE"
)


class JSONEnforcer:
    """
    JSON Enforcer with strict validation and retry mechanism.
    
    Features:
    - 3-retry mechanism with escalating warnings
    - Schema validation for agent responses
    - "DEADLY FEROCIOUS" warning messages
    - Detailed error tracking
    """
    
    MAX_RETRIES = 3
    
    def __init__(self, logger: Optional[logging.Logger] = None):
        """Initialize JSON Enforcer."""
        self.logger = logger or logging.getLogger(__name__)
        self.retry_stats = {
            "total_attempts": 0,
            "successful_attempts": 0,
            "failed_attempts": 0,
            "complete_failures": 0
        }
    
    def extract_json(self, response_text: str, strict: bool = False) -> Optional[Dict[str, Any]]:
        """
        Extract JSON from response text.
        
        Args:
            response_text: Text containing JSON
            strict: If True, only accept pure JSON (no markdown)
        
        Returns:
            Extracted JSON dict or None
        """
        if not response_text:
            return None
            
        if strict:
            # Strict mode - only accept pure JSON
            try:
                return json.loads(response_text.strip())
            except json.JSONDecodeError:
                return None
        
        # Try various extraction methods
        
        # 1. Direct parsing
        try:
            return json.loads(response_text.strip())
        except json.JSONDecodeError:
            pass
        
        # 2. Extract from markdown code blocks
        if "```json" in response_text:
            try:
                start = response_text.find("```json") + 7
                end = response_text.find("```", start)
                if end != -1:
                    json_str = response_text[start:end].strip()
                    return json.loads(json_str)
            except (json.JSONDecodeError, ValueError):
                pass
        
        # 3. Find JSON between first { and last }
        try:
            start = response_text.find('{')
            end = response_text.rfind('}')
            if start != -1 and end != -1 and end > start:
                json_str = response_text[start:end+1]
                # Clean up common issues
                json_str = json_str.replace('\n', ' ')
                json_str = json_str.replace(',}', '}')
                json_str = json_str.replace(',]', ']')
                return json.loads(json_str)
        except json.JSONDecodeError:
            pass
        
        return None
    
    def get_escalating_prompt(self, base_prompt: str, attempt: int, agent_type: str = "Agent") -> str:
        """
        Get progressively stronger prompts for each retry attempt.
        
        Args:
            base_prompt: Original prompt
            attempt: Current attempt number (1-based)
            agent_type: Type of agent for context
        
        Returns:
            Escalated prompt with warnings
        """
        if attempt == 1:
            # First attempt - normal prompt with clear instructions
            return f"""{base_prompt}

IMPORTANT: You MUST respond with valid JSON only. No explanations, no markdown."""
        
        elif attempt == 2:
            # Second attempt - stronger warning
            return f"""⚠️ WARNING: Your previous response was INVALID JSON! ⚠️

{base_prompt}

CRITICAL REQUIREMENTS:
- Your response MUST be ONLY valid JSON
- Do NOT include ANY text before or after the JSON
- Do NOT use markdown code blocks (no ```json)
- Start with {{ and end with }}
- Use double quotes for ALL strings
- Validate your JSON before responding

THIS IS YOUR SECOND ATTEMPT. RESPOND WITH VALID JSON ONLY."""
        
        elif attempt == 3:
            # Third attempt - DEADLY FEROCIOUS warning
            return f"""🔥🔥🔥 DEADLY FEROCIOUS WARNING - FINAL ATTEMPT! 🔥🔥🔥

YOUR PREVIOUS 2 RESPONSES FAILED JSON VALIDATION!
THIS IS YOUR ABSOLUTE LAST CHANCE!

{base_prompt}

⚡ DEADLY FEROCIOUS REQUIREMENTS ⚡:
1. Your ENTIRE response must be VALID JSON
2. First character MUST be {{
3. Last character MUST be }}
4. NO markdown, NO explanations, NO commentary
5. Use double quotes for ALL strings
6. Escape special characters properly (\\n, \\", \\\\)
7. No trailing commas in objects or arrays
8. All boolean values must be true/false (lowercase)

EXAMPLE FORMAT:
{{"key": "value", "number": 123, "bool": true, "array": ["item1", "item2"]}}

🚨 FAILURE TO PROVIDE VALID JSON WILL RESULT IN TASK TERMINATION! 🚨

RESPOND WITH VALID JSON ONLY - ABSOLUTELY NOTHING ELSE!"""
        
        else:
            # Beyond max attempts - emergency fallback
            return f"""SYSTEM EMERGENCY - ATTEMPT {attempt}

{base_prompt}

MINIMAL RESPONSE REQUIRED: {{"status": "emergency", "attempt": {attempt}}}"""
    
    def validate_with_schema(
        self, 
        response_json: Dict[str, Any], 
        schema: JSONSchema
    ) -> Tuple[bool, List[str]]:
        """
        Validate JSON response against schema.
        
        Args:
            response_json: JSON response to validate
            schema: Schema to validate against
        
        Returns:
            (is_valid, list_of_errors)
        """
        if not response_json:
            return False, ["Response is None or empty"]
        
        return schema.validate(response_json)
    
    async def enforce_json_response(
        self,
        execute_func,
        base_prompt: str,
        agent_type: str = "Agent",
        schema: Optional[JSONSchema] = None,
        max_retries: Optional[int] = None
    ) -> Tuple[Optional[Dict[str, Any]], int, List[str]]:
        """
        Enforce JSON response with retry mechanism.
        
        Args:
            execute_func: Function that executes the agent and returns response text
            base_prompt: Base prompt for the agent
            agent_type: Type of agent (for logging and schema selection)
            schema: Optional schema for validation
            max_retries: Optional override for max retries
        
        Returns:
            (response_json, attempts_made, errors_list)
        """
        max_retries = max_retries or self.MAX_RETRIES
        
        # Auto-select schema if not provided
        if not schema:
            if agent_type.lower() == "coder":
                schema = CODER_SCHEMA
            elif agent_type.lower() == "pe":
                schema = PE_SCHEMA
        
        attempts = 0
        response_json = None
        all_errors = []
        
        self.logger.info(f"Starting JSON enforcement for {agent_type} (max {max_retries} attempts)")
        
        while attempts < max_retries and response_json is None:
            attempts += 1
            self.retry_stats["total_attempts"] += 1
            
            self.logger.info(f"Attempt {attempts}/{max_retries} for {agent_type}")
            
            # Get escalated prompt
            prompt = self.get_escalating_prompt(base_prompt, attempts, agent_type)
            
            # Execute agent
            try:
                response_text = await execute_func(prompt)
                
                if not response_text:
                    error = f"No response received on attempt {attempts}"
                    self.logger.warning(error)
                    all_errors.append(error)
                    continue
                
                # Extract JSON with appropriate strictness
                strict_mode = (attempts >= 2)  # Use strict mode after first attempt
                response_json = self.extract_json(response_text, strict=strict_mode)
                
                if response_json:
                    self.logger.info(f"✅ Valid JSON extracted on attempt {attempts}")
                    
                    # Validate against schema if provided
                    if schema:
                        is_valid, validation_errors = self.validate_with_schema(response_json, schema)
                        
                        if not is_valid:
                            self.logger.warning(f"Schema validation failed: {validation_errors}")
                            all_errors.extend(validation_errors)
                            
                            # On schema failure, retry if not last attempt
                            if attempts < max_retries:
                                response_json = None
                                continue
                    
                    self.retry_stats["successful_attempts"] += 1
                    break
                else:
                    error = f"Failed to extract valid JSON on attempt {attempts}"
                    self.logger.warning(error)
                    all_errors.append(error)
                    self.retry_stats["failed_attempts"] += 1
                    
            except Exception as e:
                error = f"Exception on attempt {attempts}: {str(e)}"
                self.logger.error(error)
                all_errors.append(error)
                self.retry_stats["failed_attempts"] += 1
        
        # Final status
        if response_json:
            self.logger.info(f"✅ SUCCESS: Valid JSON obtained after {attempts} attempt(s)")
        else:
            self.logger.error(f"❌ FAILURE: No valid JSON after {attempts} attempts")
            self.retry_stats["complete_failures"] += 1
        
        return response_json, attempts, all_errors
    
    def get_stats(self) -> Dict[str, Any]:
        """Get retry statistics."""
        return self.retry_stats.copy()
    
    def reset_stats(self):
        """Reset retry statistics."""
        self.retry_stats = {
            "total_attempts": 0,
            "successful_attempts": 0,
            "failed_attempts": 0,
            "complete_failures": 0
        }


# Example usage function for testing
def example_usage():
    """Example of how to use JSONEnforcer."""
    import logging
    
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)
    
    enforcer = JSONEnforcer(logger)
    
    # Example execute function (would normally call Claude)
    def mock_execute(prompt: str) -> str:
        if "FINAL ATTEMPT" in prompt:
            # Simulate success on final attempt
            return '{"status": "success", "message": "Finally got it!"}'
        else:
            # Simulate failure
            return "This is not JSON, just text"
    
    # Test enforcement
    result, attempts, errors = enforcer.enforce_json_response(
        execute_func=mock_execute,
        base_prompt="Please provide a status update",
        agent_type="Test",
        max_retries=3
    )
    
    print(f"Result: {result}")
    print(f"Attempts: {attempts}")
    print(f"Errors: {errors}")
    print(f"Stats: {enforcer.get_stats()}")


if __name__ == "__main__":
    example_usage()