"""
JSON validation and enforcement for agent responses in the orchestrator.
Handles different schema requirements for different agent types.
"""

import json
import re
from typing import Dict, Any, Optional, Tuple, List
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class AgentSchema:
    """Defines the JSON schema requirements for an agent type."""
    agent_type: str
    required_keys: List[str]
    optional_keys: List[str] = None
    valid_values: Dict[str, List[str]] = None
    boolean_fields: List[str] = None
    
    def __post_init__(self):
        if self.optional_keys is None:
            self.optional_keys = []
        if self.valid_values is None:
            self.valid_values = {}
        if self.boolean_fields is None:
            self.boolean_fields = []


# Define schemas for different agent types
AGENT_SCHEMAS = {
    'coder': AgentSchema(
        agent_type='coder',
        required_keys=['task_complete', 'feedback_incorporated', 'feedback_requested', 'message', 'work_artifacts'],
        boolean_fields=['task_complete', 'feedback_incorporated', 'feedback_requested']
    ),
    'pe': AgentSchema(
        agent_type='pe',
        required_keys=['feedback_type', 'message', 'termination_signal', 'is_error'],
        optional_keys=['category', 'priority', 'research_insights', 'optimization_suggestions', 'benchmark_targets'],
        valid_values={
            'feedback_type': ['optimization', 'approved', 'continue', 'error'],
            'category': ['performance', 'memory', 'algorithm', 'architecture', 'correctness', 'quality', 'design', 'general'],
            'priority': ['critical', 'high', 'normal', 'low']
        },
        boolean_fields=['termination_signal', 'is_error']
    )
}


class JSONValidator:
    """Validates and extracts JSON from agent responses with retry capability."""
    
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        
    def extract_json_from_text(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Extract JSON from text using multiple strategies.
        """
        # Strategy 1: Direct JSON parsing
        try:
            return json.loads(text)
        except:
            pass
            
        # Strategy 2: Extract from markdown code blocks
        code_block_pattern = r'```(?:json)?\s*\n?(.*?)\n?```'
        matches = re.findall(code_block_pattern, text, re.DOTALL)
        if matches:
            for match in matches:
                try:
                    return json.loads(match)
                except:
                    continue
                    
        # Strategy 3: Find JSON between first { and last }
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1 and start < end:
            json_str = text[start:end+1]
            # Clean common issues
            json_str = re.sub(r',\s*}', '}', json_str)  # Remove trailing commas
            json_str = re.sub(r',\s*]', ']', json_str)  # Remove trailing commas in arrays
            try:
                return json.loads(json_str)
            except:
                pass
                
        return None
        
    def validate_schema(self, json_data: Dict[str, Any], schema: AgentSchema) -> Tuple[bool, List[str]]:
        """
        Validate JSON data against agent schema.
        Returns (is_valid, list_of_errors)
        """
        errors = []
        
        # Check required keys
        for key in schema.required_keys:
            if key not in json_data:
                errors.append(f"Missing required key: '{key}'")
                
        # Check valid values
        for key, valid_values in schema.valid_values.items():
            if key in json_data and json_data[key] not in valid_values:
                errors.append(f"Invalid value for '{key}': got '{json_data[key]}', expected one of {valid_values}")
                
        # Check boolean fields
        for key in schema.boolean_fields:
            if key in json_data and not isinstance(json_data[key], bool):
                errors.append(f"Field '{key}' must be boolean, got {type(json_data[key]).__name__}")
                
        return len(errors) == 0, errors
        
    def get_retry_prompt(self, agent_type: str, attempt: int, errors: List[str]) -> str:
        """
        Generate retry prompt with escalating warnings.
        """
        schema = AGENT_SCHEMAS.get(agent_type)
        if not schema:
            return ""
            
        error_msg = '\n'.join(errors)
        
        if attempt == 1:
            return f"""
**JSON VALIDATION FAILED - FIRST RETRY**

Your response was not valid JSON. Errors found:
{error_msg}

You MUST respond with ONLY valid JSON in this exact format:
{{
    {', '.join(f'"{key}": ...' for key in schema.required_keys)}
}}

NO other text, NO markdown, JUST the JSON object.
"""
        elif attempt == 2:
            return f"""
**CRITICAL ERROR - SECOND RETRY**

YOU HAVE FAILED TWICE TO PROVIDE VALID JSON!

Errors:
{error_msg}

THIS IS YOUR LAST CHANCE. Respond with ONLY this JSON structure:
{{
    {', '.join(f'"{key}": <value>' for key in schema.required_keys)}
}}

FAILURE WILL RESULT IN TASK TERMINATION!
"""
        else:
            return f"""
**FINAL WARNING - SYSTEM TERMINATION IMMINENT**

YOU HAVE REPEATEDLY FAILED TO FOLLOW INSTRUCTIONS!

{error_msg}

ONE LAST TIME - PURE JSON ONLY:
{{
    {', '.join(f'"{key}": <required_value>' for key in schema.required_keys)}
}}

THIS IS YOUR FINAL ATTEMPT!
"""
            
    def validate_and_extract(self, response: str, agent_type: str) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        """
        Validate and extract JSON from response.
        Returns (json_data, errors)
        """
        schema = AGENT_SCHEMAS.get(agent_type)
        if not schema:
            return None, [f"Unknown agent type: {agent_type}"]
            
        # Extract JSON
        json_data = self.extract_json_from_text(response)
        if json_data is None:
            return None, ["Failed to extract valid JSON from response"]
            
        # Validate against schema
        is_valid, errors = self.validate_schema(json_data, schema)
        
        if is_valid:
            return json_data, []
        else:
            return None, errors
            
    def create_validation_summary(self, agent_type: str) -> str:
        """
        Create a summary of validation requirements for an agent type.
        """
        schema = AGENT_SCHEMAS.get(agent_type)
        if not schema:
            return f"No schema defined for agent type: {agent_type}"
            
        summary = f"JSON Requirements for {agent_type.upper()} agent:\n"
        summary += f"Required keys: {', '.join(schema.required_keys)}\n"
        
        if schema.optional_keys:
            summary += f"Optional keys: {', '.join(schema.optional_keys)}\n"
            
        if schema.valid_values:
            for key, values in schema.valid_values.items():
                summary += f"Valid values for '{key}': {', '.join(values)}\n"
                
        if schema.boolean_fields:
            summary += f"Boolean fields: {', '.join(schema.boolean_fields)}\n"
            
        return summary


# Convenience function for integration
def validate_agent_response(response: str, agent_type: str, attempt: int = 0) -> Dict[str, Any]:
    """
    Validate agent response and return result dictionary.
    
    Returns:
        {
            'valid': bool,
            'json_data': dict or None,
            'errors': list of error messages,
            'retry_prompt': str or None
        }
    """
    validator = JSONValidator()
    json_data, errors = validator.validate_and_extract(response, agent_type)
    
    result = {
        'valid': json_data is not None,
        'json_data': json_data,
        'errors': errors,
        'retry_prompt': None
    }
    
    if not result['valid'] and attempt < validator.max_retries:
        result['retry_prompt'] = validator.get_retry_prompt(agent_type, attempt + 1, errors)
        
    return result