# Agent Symphony Usage Guide

## Quick Start

To run Agent Symphony for your coding tasks, you primarily need to:
1. Edit the configuration YAML files
2. Run the orchestrator command
3. Monitor the output

## Basic Workflow Command

```bash
unbuffer python3 run.py \
  --verbose \
  --coder-config my_coder_config.yaml \
  --pe-config my_pe_config.yaml \
  2>&1 | tee output.log
```

## Adapting for General Coding Tasks

### 1. Configuration-Based Customization

The system is designed to be task-agnostic. Simply modify the YAML configuration files:

#### Coder Agent Configuration (`my_coder_config.yaml`)

```yaml
agent:
  name: "Coder"
  role: "Software Developer"
  model: "claude-3-opus-20240229"
  temperature: 0.6  # 0.5-0.7 for deterministic, 0.8-0.9 for creative
  max_tokens: 4096
  agent_id: "coder_agent"

capabilities:
  - system_design
  - algorithm_optimization
  - test_driven_development
  - documentation

polling:
  enabled: true
  interval: 3
  max_retries: 3
  timeout: 45

communication:
  channel: "coder_channel"
  response_timeout: 90

workspace:
  base_path: "/tmp/my_project"
  artifacts_dir: "artifacts"
  code_dir: "src"
  tests_dir: "tests"

task:
  title: "Your Task Title Here"
  description: "Brief description of what needs to be built"
  requirements:
    - "Specific requirement 1"
    - "Specific requirement 2"
    - "Specific requirement 3"

prompt:
  main: |
    You are a skilled software developer. Your task is to [describe task].
    
    Requirements:
    - [List specific technical requirements]
    - [Include any constraints or preferences]
    - [Specify expected deliverables]
    
    Please implement this with clean, modular design.
    
    **CRITICAL OUTPUT REQUIREMENT:**
    You MUST respond with ONLY valid JSON in the following exact format:
    
    ```json
    {
      "task_complete": false,
      "feedback_incorporated": true,
      "feedback_requested": true,
      "message": "Detailed description of work done and specific feedback needed",
      "work_artifacts": ["file1.py", "file2.py", "test_file.py"]
    }
    ```
    
    **STRICT RULES:**
    1. DO NOT include any text before or after the JSON object
    2. DO NOT use markdown code blocks - just the raw JSON
    3. ENSURE all boolean fields are lowercase (true/false, not True/False)
    4. ALWAYS set feedback_requested=true (required for agent interaction)
```

#### Evaluation Agent Configuration (`my_pe_config.yaml`)

```yaml
agent:
  name: "Evaluator"
  role: "Technical Reviewer"  # Or "Product Engineer", "Code Reviewer", etc.
  model: "claude-3-opus-20240229"
  temperature: 0.8
  max_tokens: 4096
  agent_id: "pe_agent"

capabilities:
  - code_review
  - architecture_analysis
  - performance_optimization
  - security_assessment
  - best_practices

polling:
  enabled: true
  initial_delay: 10  # Give coder time to start
  interval: 5
  max_retries: 5
  timeout: 60

communication:
  channel: "pe_channel"
  response_timeout: 120

workspace:
  base_path: "/tmp/my_project"
  artifacts_dir: "artifacts"
  reviews_dir: "reviews"

review:
  auto_approve_threshold: 0.9
  require_approval_for:
    - architecture_decisions
    - security_implementations
    - performance_critical_code

task:
  description: "Review and provide feedback on [your task]"
  focus_areas:
    - "Code quality and best practices"
    - "Architecture and design patterns"
    - "Testing and error handling"
    - "Performance considerations"

prompt:
  json_enforcement: |
    **CRITICAL: You MUST respond with ONLY valid JSON**
    
    **REQUIRED JSON SCHEMA:**
    {
      "feedback_type": "optimization" | "approved" | "continue" | "error",
      "message": "your detailed feedback message here",
      "termination_signal": false,
      "is_error": false,
      "category": "general" | "performance" | "security" | "architecture" | "testing",
      "priority": "critical" | "high" | "normal" | "low"
    }
  
  main: |
    You are a [role] reviewing the [task type] implementation.
    Please analyze the code for:
    
    1. [Review criterion 1]
    2. [Review criterion 2]
    3. [Review criterion 3]
    4. [Review criterion 4]
    
    Provide constructive feedback and suggestions for improvement.
```

### 2. Task-Specific Templates

#### Web Development Task

**Coder Config:**
```yaml
task:
  title: "E-commerce Shopping Cart API"
  description: "Build REST API for shopping cart functionality"
  requirements:
    - "RESTful design with proper HTTP methods"
    - "JWT authentication and authorization"
    - "Database integration with transactions"
    - "Comprehensive error handling"
    - "API documentation with OpenAPI/Swagger"
```

**Evaluation Config:**
```yaml
task:
  focus_areas:
    - "RESTful API design principles"
    - "Security and authentication implementation"
    - "Database transaction handling"
    - "API documentation completeness"
```

#### Data Science/ML Task

**Coder Config:**
```yaml
task:
  title: "Customer Churn Prediction Model"
  description: "Build ML pipeline for predicting customer churn"
  requirements:
    - "Data preprocessing and feature engineering"
    - "Model selection and hyperparameter tuning"
    - "Cross-validation and performance metrics"
    - "Model explainability (SHAP/LIME)"
    - "Deployment-ready code with serving API"
```

**Evaluation Config:**
```yaml
task:
  focus_areas:
    - "Data preprocessing correctness"
    - "Model evaluation methodology"
    - "Code efficiency and scalability"
    - "Production readiness"
```

#### DevOps/Infrastructure Task

**Coder Config:**
```yaml
task:
  title: "Kubernetes Deployment Pipeline"
  description: "Create automated deployment pipeline for microservices"
  requirements:
    - "Container optimization for each service"
    - "Kubernetes manifests with proper resource limits"
    - "CI/CD pipeline with GitHub Actions"
    - "Monitoring and alerting setup"
    - "Zero-downtime deployment strategy"
```

**Evaluation Config:**
```yaml
task:
  focus_areas:
    - "Container security best practices"
    - "Kubernetes resource optimization"
    - "CI/CD pipeline reliability"
    - "Monitoring coverage"
```

### 3. Advanced Usage Options

#### Custom Workspace Organization

```yaml
workspace:
  base_path: "/path/to/your/project"
  artifacts_dir: "output"
  code_dir: "src"
  reviews_dir: "reviews"
  documentation_dir: "docs"
```

#### Polling Configuration

```yaml
polling:
  enabled: true
  initial_delay: 5  # seconds before first poll
  interval: 3       # seconds between polls
  max_retries: 5
  timeout: 45       # seconds per task
```

#### Model Selection

```yaml
agent:
  model: "claude-3-opus-20240229"      # Most capable
  # model: "claude-3-sonnet-20240229"  # Balanced
  # model: "claude-3-haiku-20240307"   # Fastest
```

### 4. JSONL Compaction Settings

The system automatically compacts Claude's JSONL conversation files when they exceed a threshold to prevent performance issues. This is configurable:

```yaml
# Default settings
--compact-threshold 600000   # 600k characters (default)
--compact-max-value 2000     # 2k max characters per JSON value (default)

# For longer conversations
--compact-threshold 1000000  # 1M characters
--compact-max-value 5000     # 5k max value

# Set preserve lines to high number to effectively disable compaction
--compact-preserve-lines 10000
```

You can also use environment variables:
```bash
export AGENT_SYMPHONY_COMPACT_THRESHOLD=1000000
export AGENT_SYMPHONY_COMPACT_MAX_VALUE=5000
```

### 5. Command Line Options

```bash
# Basic execution (monitor and JSON enforcement enabled by default)
python3 main.py --coder-config config.yaml --pe-config pe.yaml

# With verbose output
python3 main.py --verbose --coder-config config.yaml --pe-config pe.yaml

# Clear previous state and start fresh
python3 main.py --coder-config config.yaml --pe-config pe.yaml

# Custom workspace
python3 main.py --workspace /my/project/dir --coder-config config.yaml --pe-config pe.yaml
```

### 5. Monitoring and Debugging

#### Real-time Monitoring
```bash
# Watch the log file
tail -f output.log

# Monitor message queue activity
# Check system message queues (specific commands depend on your queue system)
# Example: Check queue status
queue-status --all

# Check task queue lengths
queue-length agent:tasks
queue-length evaluation:tasks
```

#### Debug Mode
```bash
# Enable all debug output
python3 main.py --verbose --coder-config config.yaml --pe-config pe.yaml

# Check JSONL conversation files
cat /tmp/agent_symphony_*/agent_conversation.jsonl | jq .
cat /tmp/agent_symphony_*/evaluation_conversation.jsonl | jq .
```

### 6. Best Practices

1. **Start Simple**: Begin with basic task descriptions and iterate
2. **Clear Requirements**: Be specific in your requirements list
3. **Review Focus**: Align evaluation review criteria with your quality standards
4. **Clear State**: Message queues are managed automatically
5. **Monitor Progress**: Use `tee` to save logs while watching output
6. **Workspace Management**: Use meaningful workspace paths for organization
7. **Version Control**: Save your config files for reuse and sharing

### 7. Common Issues and Solutions

**Issue**: Agents not communicating
- **Solution**: Ensure message queue system is running

**Issue**: JSON validation errors
- **Solution**: Keep JSON schema sections unchanged in configs

**Issue**: Task not completing
- **Solution**: Check termination conditions in both agent outputs

**Issue**: Feedback not being incorporated  
- **Solution**: Check that monitoring is active (enabled by default)

## Example: Building a REST API

1. Create `api_coder.yaml`:
```yaml
task:
  title: "User Management REST API"
  requirements:
    - "CRUD operations for users"
    - "Password hashing with bcrypt"
    - "JWT authentication"
    - "Input validation"
    - "PostgreSQL integration"
```

2. Create `api_pe.yaml`:
```yaml
task:
  focus_areas:
    - "API security best practices"
    - "Database query optimization"
    - "Error handling completeness"
    - "API documentation"
```

3. Run:
```bash
python3 agent_symphony/src2/parallel_orchestrator/main.py \
  --verbose \
  --coder-config api_coder.yaml \
  --pe-config api_pe.yaml \
  2>&1 | tee api_build.log
```

4. Find outputs in workspace directory (check log for path)

## Summary

Agent Symphony is highly flexible and can handle any coding task through configuration. The system includes built-in monitoring, JSON enforcement, polling, and message queue management. The key is crafting clear task descriptions and review criteria in your YAML files. No code changes are needed for different task types - the system adapts based on your configurations.