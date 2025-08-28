# Configuration Files

This directory contains configuration files for the multi-agent orchestration system.

## Agent Types

### Implementation Agent
- **Role**: Performs coding and implementation tasks
- **Config**: `*_implementation_agent_config.yaml` or `implementation_agent_config.yaml`
- **Responsibilities**: 
  - Write code according to specifications
  - Produce work artifacts and documentation
  - Incorporate feedback for continuous improvement
  - Communicate implementation progress clearly

### Process Evaluation (PE) Agent  
- **Role**: Evaluates the implementation process and provides feedback
- **Config**: `*_review_agent_config.yaml` or `review_agent_config.yaml`
- **Responsibilities**:
  - Review code quality and implementation approach
  - Assess adherence to requirements and best practices
  - Provide constructive, actionable feedback
  - Monitor progress and control workflow termination
  - Act as a quality gate in the development process

## Configuration Files

### General Examples
- `example_implementation_agent_config.yaml` - Template for implementation agents
- `example_review_agent_config.yaml` - Template for Process Evaluation (PE) agents
- `example_task.md` - Example workflow demonstrating agent interaction

### Domain-Specific Configurations
- `gbdt_m1_trading/` - Trading algorithm development configurations
  - `implementation_agent_config.yaml` - GBDT M1 trading implementation
  - `review_agent_config.yaml` - Trading-specialized PE agent

## Key Configuration Elements

### Agent Identity
```yaml
agent_id: review_agent               # Agent identifier
agent_type: process_evaluation       # PE agent type for evaluation role
```

### Role Definition
Process Evaluation agents should include clear descriptions of their evaluation focus:
- Code quality assessment
- Implementation process monitoring  
- Feedback generation and delivery
- Termination control based on quality criteria

### JSON Schema Requirements
PE agents must preserve all implementation agent fields while adding evaluation-specific fields:
```yaml
json_schema:
  required_fields:
    - feedback_type      # Type of evaluation feedback
    - message           # Feedback content
    - termination_signal # Workflow control
    - is_error          # Error condition flag
  preserve_all_fields: true  # Maintain implementation context
```

## Usage

1. Copy appropriate template files for your use case
2. Customize system prompts for domain-specific evaluation criteria
3. Adjust polling intervals and Redis configurations as needed
4. Ensure PE agent descriptions focus on process evaluation and feedback generation

The PE (Process Evaluation) agent is designed to work collaboratively with implementation agents to ensure high-quality outputs through continuous evaluation and feedback.