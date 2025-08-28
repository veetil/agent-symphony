# Agent Symphony: Multi-Agent Orchestration Framework

> *Advanced multi-agent coordination framework for AI-powered software development*

[![Python](https://img.shields.io/badge/Python-3.8%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Status](https://img.shields.io/badge/Status-Production%20Ready-brightgreen.svg)]()
[![Redis](https://img.shields.io/badge/Redis-Required-red.svg)](https://redis.io/)
[![Claude](https://img.shields.io/badge/Claude-3.0-purple.svg)](https://anthropic.com/)

**Repository**: [https://github.com/veetil/agent-symphony](https://github.com/veetil/agent-symphony)

## 📋 Overview

Agent Symphony is a sophisticated multi-agent orchestration framework where specialized AI agents work in parallel to accelerate software development. The system coordinates:

- **Coder Agent**: Executes implementation tasks and produces structured work artifacts
- **Process Evaluation Agent**: Reviews work quality, provides feedback, and controls workflow termination

By enabling true parallel execution with real-time feedback loops, Agent Symphony achieves 60-80% faster development cycles while maintaining high code quality through continuous review.

## ✨ Key Features

### Core Capabilities
- **Two-Agent Coordination**: Seamless Coder↔Process Evaluation agent interaction
- **Redis-Based Task Queue**: Scalable task management with priority support
- **Claude CLI Integration**: Direct integration with Anthropic's Claude
- **JSON Enforcement**: Strict validation with 3-retry escalation
- **Hook System**: Real-time feedback injection without blocking
- **Termination Control**: Intelligent workflow completion detection
- **Session Management**: Maintains conversation context across interactions

### Advanced Features
- **Single Queue Architecture**: Simplified design with metadata-based filtering
- **Hook-Eligible Tasks**: Priority processing for time-sensitive feedback
- **JSONL Audit Trail**: Complete interaction history for debugging
- **Workspace Management**: Organized artifact storage and retrieval
- **Global State Coordination**: Redis-based state synchronization
- **Modular Design**: Clean separation of concerns with reusable components

## 📁 Project Structure

```
agent-symphony/
├── src/                       # Core modules
│   ├── core/                 # Core utilities
│   │   ├── redis_utils.py    # Redis client and operations
│   │   ├── claude_utils.py   # Claude CLI wrapper with retry
│   │   ├── json_enforcer.py  # JSON validation with retry
│   │   ├── task_manager.py   # Task queue management
│   │   ├── constants.py      # System constants
│   │   └── trimmer_utils.py  # JSONL compaction utilities
│   ├── agents/               # Agent implementations
│   │   ├── coder_agent.py    # Coder agent
│   │   └── pe_agent.py       # Process Evaluation agent
│   ├── parallel_orchestrator/ # Orchestration system
│   │   ├── main.py           # Entry point with CLI
│   │   ├── orchestrator.py   # Core orchestrator
│   │   ├── agent_runners.py  # Agent execution
│   │   ├── pe_monitor.py     # PE monitoring system
│   │   └── coder_monitor.py  # Coder monitoring system
│   ├── polling/              # Polling system
│   │   ├── polling_config.py # Polling configuration
│   │   └── agent_polling_wrapper.py # Polling wrapper
│   └── monitoring/           # Monitoring utilities
│       └── session_capture.py # Session management
│
├── configs/                  # Configuration examples
│   ├── example_coder_agent_config.yaml
│   ├── example_process_evaluation_agent_config.yaml
│   └── gbdt_m1_trading/     # Example ML trading config
│
├── run.py                    # Main entry point
├── requirements.txt          # Python dependencies
├── README.md                 # This file
├── USAGE.md                  # Detailed usage guide
├── CLAUDE.md                 # Critical reference
├── MIGRATION.md              # Migration guide
└── LICENSE                   # MIT License
```

## 🛠️ Installation

### Prerequisites
- Python 3.8+
- Node.js 18+ (for Claude CLI)
- Redis server (6.0+)
- Claude Code CLI (see installation below)
- Active Claude subscription (Max plan recommended)

### Setup

1. **Clone the repository**
```bash
git clone https://github.com/veetil/agent-symphony.git
cd agent-symphony
```

2. **Install Python dependencies**
```bash
pip install -r requirements.txt
# or
pip install redis pyyaml
```

3. **Install Claude Code CLI**
```bash
npm install -g @anthropic-ai/claude-code
```

4. **Configure Claude**
```bash
# Login to Claude
claude login
# Follow prompts to authenticate

# IMPORTANT: Unset API key to trigger Max plan
unset ANTHROPIC_API_KEY
```

4. **Start Redis server**
```bash
redis-server
```

## 🚦 Quick Start

### Basic Usage

```bash
# Run with default settings (all features enabled)
python run.py \
    --coder-config configs/example_coder_agent_config.yaml \
    --process-evaluation-config configs/example_process_evaluation_agent_config.yaml
```

### Workspace Management

Agent Symphony automatically creates a workspace directory for each run where all generated code and artifacts are stored:

- **Default location**: `/tmp/agent_symphony_YYYYMMDD_HHMMSS/` (e.g., `/tmp/agent_symphony_20250828_143022/`)
- **Custom workspace**: Use `--workspace /your/custom/path` to specify location
- **Final code**: All generated source code, tests, and documentation will be organized in the workspace
- **Directory structure**: The workspace contains:
  - `.claude/hooks/` - Claude hook scripts for agent communication
  - `communication/` - JSONL conversation files
  - Agent-generated files (source code, tests, docs) based on task

Example:
```bash
# Use custom workspace
python run.py \
    --workspace /home/user/myproject \
    --coder-config configs/example_coder_agent_config.yaml \
    --process-evaluation-config configs/example_process_evaluation_agent_config.yaml
```

### Configuration Files

For best results, use detailed configurations like our GBDT M1 Trading example:

#### Implementation Agent Configuration (`configs/gbdt_m1_trading/coder_agent_config.yaml`)
```yaml
agent:
  name: "Coder"
  role: "High-Performance Systems Developer"
  model: "claude-3-opus-20240229"
  temperature: 0.6  # Lower for focused technical implementation
  max_tokens: 4096
  agent_id: "coder_agent"

capabilities:
  - high_performance_computing
  - parallel_programming
  - financial_algorithms
  - apple_silicon_optimization
  - gradient_boosting_implementation

polling:
  enabled: true
  interval: 3
  max_retries: 3
  timeout: 45

workspace:
  base_path: "/tmp/gbdt_m1_trading"
  artifacts_dir: "artifacts"
  code_dir: "src"
  benchmarks_dir: "benchmarks"
  tests_dir: "tests"

task:
  title: "High-Performance GBDT Library for M1 Mac"
  description: "Build an optimized gradient boosted decision tree library for financial futures trading on Apple M1"
  requirements:
    - "Leverage Apple M1 architecture (ARM64, Neural Engine, unified memory)"
    - "Implement core GBDT algorithms with extreme optimization"
    - "Support real-time futures trading data processing"
    - "Minimize latency for tick-by-tick predictions"
    - "Use SIMD/NEON instructions for vectorization"
    - "Implement parallel tree construction"
    - "Support for categorical features common in trading"
    - "Memory-efficient for large datasets"
    - "Python bindings with zero-copy data transfer"
    - "Comprehensive benchmarking suite"

prompt:
  main: |
    You are an expert systems developer specializing in high-performance computing and financial algorithms. 
    Your task is to build a gradient boosted decision tree (GBDT) library specifically optimized for Apple M1 processors.

    Key Technical Requirements:
    1. **M1 Architecture Optimization**:
       - Use ARM64 NEON SIMD instructions
       - Leverage unified memory architecture
       - Optimize for M1's cache hierarchy
    
    2. **GBDT Implementation**:
       - Histogram-based algorithm for fast training
       - Parallel tree construction
       - Efficient categorical features handling
    
    3. **Financial Trading Features**:
       - Sub-millisecond prediction latency
       - Support for time-series features
       - Built-in feature importance
    
    CRITICAL OUTPUT REQUIREMENT:
    You MUST respond with ONLY valid JSON in the following exact format:
    {
      "task_complete": false,
      "feedback_incorporated": true,
      "feedback_requested": true,
      "message": "Detailed description of work done and specific feedback needed",
      "work_artifacts": ["file1.cpp", "file2.py", "benchmark_results.txt"]
    }
```

#### Process Evaluation Agent Configuration (`configs/gbdt_m1_trading/pe_agent_config.yaml`)
```yaml
agent:
  name: "PE"
  role: "Process Evaluation & Performance Optimization Expert"
  model: "claude-3-opus-20240229"
  temperature: 0.8  # Higher for creative optimization insights
  agent_id: "pe_agent"

capabilities:
  - apple_silicon_expertise
  - performance_profiling
  - algorithm_optimization
  - financial_systems_analysis
  - code_review
  - research_synthesis

polling:
  enabled: true
  initial_delay: 10  # Give coder time to start
  interval: 5  # Check less frequently for deeper analysis
  timeout: 60

review:
  auto_approve_threshold: 0.95  # High bar for performance
  require_approval_for:
    - architecture_decisions
    - optimization_strategies
    - algorithm_selection
    - memory_management

task:
  description: "Process evaluation and optimization guidance for GBDT M1 implementation"
  focus_areas:
    - "M1 architecture optimization opportunities"
    - "Algorithm correctness and efficiency"
    - "Memory access patterns and cache optimization"
    - "Parallelization strategies"
    - "Trading latency requirements"
    - "Benchmarking methodology"
    - "Integration with Python ecosystem"

evaluation_criteria:
  performance:
    - "Sub-millisecond prediction latency achieved"
    - "Efficient use of M1 SIMD instructions"
    - "Memory bandwidth optimization"
    - "Cache-friendly data structures"
  correctness:
    - "GBDT algorithm implementation accuracy"
    - "Numerical stability in computations"
    - "Thread safety in parallel sections"
  trading_features:
    - "Real-time data processing capability"
    - "Feature importance calculation"
    - "Model persistence and loading speed"

research_areas:
  - "Latest M1 optimization techniques"
  - "GBDT implementation papers"
  - "Financial ML best practices"
  - "Low-latency system design"

prompt:
  main: |
    You are a process evaluation expert specializing in Apple Silicon optimization and financial ML systems.
    
    Your role is to:
    1. Review the GBDT implementation for correctness and performance
    2. Identify M1-specific optimization opportunities
    3. Ensure trading latency requirements are met
    4. Guide architecture decisions for maximum performance
    
    CRITICAL: Respond with ONLY valid JSON including ALL fields from the Coder's response plus:
    {
      "feedback_type": "suggestion|requirement|approval",
      "message": "Your detailed feedback",
      "termination_signal": false,
      "is_error": false
    }
```

## 🏗️ Architecture

### System Components

```
                        ┌─────────────────┐
                        │   Redis Queue   │
                        │   (Central Hub) │
                        └────────┬────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
        ▼                        ▼                        ▼
┌──────────────┐         ┌──────────────┐         ┌──────────────┐
│ Task Manager │         │    Tasks     │         │   Variables  │
└──────────────┘         │    Queue     │         │    Store     │
        │                └──────────────┘         └──────────────┘
        │                        │
        ▼                        ▼
┌──────────────┐         ┌─────────────────────┐
│ Coder Agent  │◀────────│Process Evaluation   │
│              │         │      Agent          │
└──────┬───────┘         └─────────┬───────────┘
       │                           │
       ▼                           ▼
┌──────────────┐         ┌──────────────┐
│  Claude CLI  │         │  Claude CLI  │
└──────────────┘         └──────────────┘
```

### Workflow Sequence

1. **Task Submission**: User submits task via Task Manager
2. **Queue Processing**: Coder Agent dequeues and processes task
3. **JSON Validation**: Response validated with retry mechanism
4. **Process Evaluation Review**: Process Evaluation Agent reviews work and provides feedback
5. **Termination Check**: System checks if both agents agree on completion
6. **Workflow End**: Task marked complete or continues with feedback

### Termination Logic

The workflow terminates when BOTH conditions are met:
- `CODER_TASK_COMPLETE = true` (Coder finished the task)
- `PE_TERMINATION_SIGNAL = true` (Process Evaluation approves the work)

## 📊 Module Documentation

### Core Modules

#### `redis_utils.py`
- **RedisClient**: Unified Redis interface
- **TaskQueue**: Task queue operations
- **GlobalVariableManager**: Global state management
- **HookTaskQueue**: Hook-eligible task handling

#### `claude_utils.py`
- **ClaudeExecutor**: Claude CLI wrapper with retry
- **PromptBuilder**: Structured prompt generation
- **SessionManager**: Session continuity management
- **JSONEnforcer**: Response validation

#### `task_manager.py`
- **TaskManager**: Complete task lifecycle management
- Queue operations, status tracking, result storage

#### `json_enforcer.py`
- **JSONEnforcer**: Strict JSON validation
- **JSONSchema**: Schema definitions for agents
- 3-level retry with escalating warnings

#### `termination_controller.py`
- **TerminationController**: Workflow termination logic
- **TerminationState**: State tracking
- Simple AND logic for termination decision

### Agent Modules

#### `agents/coder_agent.py`
- Executes coding tasks
- Produces JSON responses with required schema
- Sets task completion flags
- Requests Process Evaluation feedback

#### `agents/pe_agent.py`
- Reviews Coder work
- Provides structured feedback
- Controls termination signal
- Validates work quality


## 🔧 Configuration

### Redis Configuration
```python
# Default configuration (DB 15 for testing)
redis_client = RedisClient(
    host='localhost',
    port=6379,
    db=15  # Isolated DB for Process Evaluation-Coder
)
```

### Claude Configuration
```python
# Timeout and retry settings
claude_executor = ClaudeExecutor(
    timeout=600,      # 10 minutes max
    max_retries=3     # Retry failed requests
)
```

### JSON Schema Configuration
```python
# Coder Agent Schema
CODER_SCHEMA = JSONSchema(
    required_keys=[
        'task_complete',
        'feedback_incorporated',
        'feedback_requested',
        'message',
        'work_artifacts'
    ],
    agent_type="Coder"
)

# Process Evaluation Agent Schema
PE_SCHEMA = JSONSchema(
    required_keys=[
        'feedback_type',
        'message',
        'termination_signal',
        'is_error'
    ],
    agent_type="PE"
)
```

## 📈 Performance Considerations

### Scalability
- **Horizontal**: Multiple agents can process tasks in parallel
- **Vertical**: Increase Redis memory and CPU cores
- **Queue Management**: Single queue with efficient filtering

### Optimization Tips
- Use connection pooling for Redis
- Implement session caching for Claude
- Enable hook system for priority tasks
- Monitor queue length and processing rates

## 🔒 Security

### Best Practices
- Store API keys in environment variables
- Use Redis AUTH for production
- Implement rate limiting for Claude API
- Sanitize user inputs before processing
- Regular cleanup of temporary files

### Environment Variables
```bash
export REDIS_PASSWORD="your-redis-password"
export AGENT_SYMPHONY_WORKSPACE="/secure/workspace/path"  # Optional
```

## 🐛 Troubleshooting

### Common Issues

1. **Redis Connection Failed**
   - Ensure Redis server is running
   - Check host/port configuration
   - Verify network connectivity

2. **Claude CLI Errors**
   - Verify API key is valid
   - Check rate limits
   - Ensure proper authentication

3. **JSON Validation Failures**
   - Review agent prompts
   - Check schema definitions
   - Enable verbose logging

4. **Workflow Not Terminating**
   - Verify both termination flags
   - Check global state in Redis
   - Review termination controller logs

### Debug Mode
```python
# Enable verbose logging
import logging
logging.basicConfig(level=logging.DEBUG)

# Run with verbose output
agent = CoderAgent(verbose=True)
```

## 📚 Getting Started

1. **Set up Configuration**: Copy example configs and modify for your task
2. **Run Basic Workflow**: Start with default settings to see it work
3. **Monitor Progress**: Watch the logs to understand the flow
4. **Customize Settings**: Adjust compaction, polling, and other parameters
5. **Build Your Application**: Create task-specific configurations

## 🤝 Contributing

Contributions are welcome! Please:
1. Fork the repository
2. Create a feature branch
3. Follow existing code patterns
4. Add tests for new features
5. Update documentation
6. Submit a pull request

## 📄 License

MIT License - see [LICENSE](LICENSE) file for details

## 🙏 Acknowledgments

- Built on battle-tested patterns from real-world usage
- Inspired by multi-agent coordination systems
- Powered by Anthropic's Claude AI
- Redis for reliable task management
- Community feedback and contributions

## 📞 Support

For issues, questions, or contributions:
- Open an issue on [GitHub](https://github.com/veetil/agent-symphony)
- Check the [Usage Guide](USAGE.md)
- Review [Migration Guide](MIGRATION.md) for upgrade instructions
- See [CLAUDE.md](CLAUDE.md) for technical reference

---

**Agent Symphony** - Multi-Agent Orchestration Framework