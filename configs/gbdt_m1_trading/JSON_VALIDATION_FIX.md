# JSON Validation Fix for PE-Coder v2

## Problem Identified

When running the GBDT M1 Trading configuration, the PE agent returned invalid JSON (plain text) at line 180 of the JSONL file. The JSON enforcement mechanism was not being applied because:

1. The orchestrator's `run_pe_agent()` function bypasses the PE agent class entirely
2. It directly executes Claude CLI without any JSON validation or retry logic
3. The output goes straight to the JSONL file without validation

## Solution Implemented (Option 3)

I've created a flexible post-processing validation system that handles different JSON schemas for different agents:

### 1. **JSON Validator Module** (`json_validator.py`)
- Defines agent-specific schemas (coder, pe)
- Provides validation functions with detailed error messages
- Generates retry prompts with escalating warnings
- Supports multiple JSON extraction strategies

### 2. **Agent Runner Updates** (`agent_runners.py`)
- Added JSON validation after agent completion
- Captures final responses for validation
- Logs validation errors and warnings
- Shows what retry prompts SHOULD have been applied

### 3. **Enhanced Runner with Retry** (`agent_runner_with_retry.py`)
- Provides full retry logic implementation
- Wraps existing runners with validation
- Supports up to 3 retries with escalating warnings
- Processes validated responses appropriately

## How It Works

### Agent-Specific Schemas

**Coder Agent Schema:**
```python
required_keys=['task_complete', 'feedback_incorporated', 'feedback_requested', 'message', 'work_artifacts']
boolean_fields=['task_complete', 'feedback_incorporated', 'feedback_requested']
```

**PE Agent Schema:**
```python
required_keys=['feedback_type', 'message', 'termination_signal', 'is_error']
valid_values={
    'feedback_type': ['optimization', 'approved', 'continue', 'error'],
    'category': ['performance', 'memory', 'algorithm', 'architecture', 'correctness'],
    'priority': ['critical', 'high', 'normal', 'low']
}
boolean_fields=['termination_signal', 'is_error']
```

### Validation Process

1. **Extract JSON** from response using multiple strategies:
   - Direct JSON parsing
   - Extract from markdown code blocks
   - Find JSON between { and }
   - Clean common issues (trailing commas, newlines)

2. **Validate Schema** based on agent type:
   - Check required keys present
   - Validate value constraints
   - Ensure boolean fields are booleans

3. **Generate Retry Prompts** with escalating severity:
   - Attempt 1: "JSON VALIDATION FAILED - FIRST RETRY"
   - Attempt 2: "CRITICAL ERROR - SECOND RETRY"
   - Attempt 3: "FINAL WARNING - SYSTEM TERMINATION IMMINENT"

## Usage

### Current Implementation (Logging Only)
The current implementation logs validation failures but doesn't retry:

```python
# In agent_runners.py
validation_result = validate_agent_response(final_response, 'pe', attempt=0)
if not validation_result['valid']:
    logger.error(f"❌ PE agent returned invalid JSON!")
    logger.error(f"   Errors: {', '.join(validation_result['errors'])}")
```

### Full Retry Implementation
To enable full retry logic, use the enhanced runner:

```python
# Import the enhanced runner
from parallel_orchestrator.agent_runner_with_retry import run_pe_agent_with_retry

# Replace the original call
await run_pe_agent_with_retry(orchestrator, session_id, coder_jsonl_path)
```

## Benefits

1. **Flexible Schema Support**: Different agents have different JSON requirements
2. **Detailed Error Messages**: Clear indication of what's wrong
3. **Multiple Extraction Strategies**: Handles various response formats
4. **Escalating Warnings**: Increasingly stern messages to enforce compliance
5. **Backward Compatible**: Doesn't break existing functionality

## Future Enhancements

1. **Integration Options**:
   - Modify orchestrator to use enhanced runners by default
   - Add configuration flag to enable/disable retry logic
   - Implement retry logic for Coder agent as well

2. **Advanced Features**:
   - Custom retry counts per agent type
   - Schema versioning support
   - Automatic schema discovery from config files
   - Metrics tracking for validation failures

## Example Output

When validation fails, you'll see:
```
❌ PE agent returned invalid JSON!
   Errors: Missing required key: 'termination_signal'
   Response preview: I'll analyze the Coder's implementation...
📝 JSON enforcement that SHOULD have been applied:

**JSON VALIDATION FAILED - FIRST RETRY**

Your response was not valid JSON. Errors found:
Missing required key: 'termination_signal'

You MUST respond with ONLY valid JSON in this exact format:
{
    "feedback_type": ..., "message": ..., "termination_signal": ..., "is_error": ...
}

NO other text, NO markdown, JUST the JSON object.
```

This solution effectively handles different JSON schema requirements for different agents while providing clear feedback and retry mechanisms.