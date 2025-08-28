# Agent Symphony Architecture

## Overview

Agent Symphony is a multi-agent Redis-based orchestration system that coordinates two specialized AI agents to perform complex coding tasks through an automated workflow.

## Core Agents

### Implementation Agent
- **Role**: Performs coding tasks and produces work artifacts
- **Responsibilities**:
  - Execute implementation tasks based on requirements
  - Generate code, documentation, and other deliverables
  - Produce JSON artifacts with structured output
  - Request feedback when needed
  - Incorporate feedback into subsequent iterations

### Process Evaluation Agent (PE Agent)
- **Role**: Reviews and evaluates the Implementation Agent's work, controlling workflow termination
- **Responsibilities**:
  - Evaluate work quality and completeness
  - Provide structured feedback for improvements
  - Make termination decisions based on task completion criteria
  - Ensure work meets quality standards
  - Control the overall workflow progression

## System Components

### Redis
- **Database**: Uses Redis DB 15 for all operations
- **Purpose**: Task queues, global state management, and session persistence
- **Key Structures**:
  - `implementation_agent:tasks` - Implementation task queue
  - `review_agent:tasks` - Process Evaluation task queue
  - `hook_tasks` - Priority feedback queue
  - `global:*` - System state flags
  - `{agent}:session:{id}` - Session continuity data

### Claude CLI
- **Purpose**: AI execution engine with JSON enforcement
- **Features**:
  - Subprocess execution with 600s timeout
  - Automatic JSON validation and retry logic
  - Token-based polling integration
  - Hook system for real-time feedback

### Orchestration System

#### Main Components
- `parallel_orchestrator/main.py`: Entry point
- `parallel_orchestrator/orchestrator.py`: Core workflow coordination
- `parallel_orchestrator/agent_runners.py`: JSON enforcement and Claude execution
- `polling/agent_polling_wrapper.py`: Token checking and tempo control
- `parallel_orchestrator/pe_monitor.py`: Process Evaluation monitoring

## Workflow Architecture

```
main.py → MLParallelAgentOrchestrator → AgentRunners (parallel)
   ↓                                          ↓
Redis (tasks/state) ← → Claude CLI (with polling wrapper)
   ↓                                          ↓  
HookManager → PE Monitor → Termination Controller
```

## JSON Communication Schema

### Implementation Agent Output
Required fields:
- `task_complete`: Boolean indicating task completion status
- `feedback_incorporated`: Boolean indicating if feedback was processed
- `feedback_requested`: Boolean indicating if feedback is needed
- `message`: Human-readable status message
- `work_artifacts`: Structured output of completed work

### Process Evaluation Agent Output
Required fields:
- `feedback_type`: Category of feedback provided
- `message`: Detailed feedback content
- `termination_signal`: Boolean controlling workflow termination
- `is_error`: Boolean indicating error conditions
- All other fields are preserved from input

## Termination Logic

The system concludes when both conditions are met:
```python
IMPLEMENTATION_TASK_COMPLETE = redis.get("global:IMPLEMENTATION_TASK_COMPLETE") == "true"
REVIEW_TERMINATION_SIGNAL = redis.get("global:REVIEW_TERMINATION_SIGNAL") == "true"
```

## Configuration Structure

Each agent uses YAML configuration:
```yaml
agent_id: implementation_agent/review_agent  # Unique agent identifier
model: claude-3-opus-20240229                # AI model specification
temperature: 0.1                             # Generation randomness
polling:
  enabled: true                              # Enable polling wrapper
  interval: 3                                # Polling interval in seconds
  check_file: /Users/mi/.claude_token_check  # Token validation file
```

## Integration Points

- **Hook System**: Python subprocess execution for real-time feedback channels
- **Session Management**: Persistent JSONL files for conversational context
- **Process Evaluation Monitor**: File watching and JSONL parsing for completeness tracking
- **Polling Integration**: Token-based flow control with automatic JSON enforcement injection

## Key Features

- **Parallel Execution**: Both agents can operate simultaneously
- **Feedback Loop**: Real-time communication between agents via Redis queues
- **Session Persistence**: Conversation history maintained across restarts
- **Quality Control**: Process Evaluation Agent ensures work meets standards before termination
- **Monitoring**: Comprehensive logging and debugging capabilities
- **Error Recovery**: Automatic retry logic with JSON validation