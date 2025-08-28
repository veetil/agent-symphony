# Agent Symphony Installation Guide

This guide provides step-by-step instructions for installing and setting up Agent Symphony, a multi-agent orchestration system featuring Implementation Agents and Process Evaluation (PE) Agents.

## System Requirements

### Operating System
- Linux (Ubuntu 18.04+, CentOS 7+)
- macOS (10.15+)
- Windows 10/11 with WSL2

### Software Dependencies
- Python 3.8 or higher
- Node.js 18+ (for Claude Code CLI)
- Redis 6.0 or higher
- Git
- Claude Code CLI (Anthropic's official CLI tool)

### Hardware Requirements
- Minimum: 4GB RAM, 2 CPU cores, 10GB disk space
- Recommended: 8GB+ RAM, 4+ CPU cores, 50GB+ disk space

## Installation Steps

### 1. System Preparation

#### Ubuntu/Debian
```bash
sudo apt update
sudo apt install python3 python3-pip python3-venv git redis-server
```

#### macOS (using Homebrew)
```bash
brew install python@3.9 git redis
brew services start redis
```

#### CentOS/RHEL
```bash
sudo yum install python3 python3-pip git redis
sudo systemctl start redis
sudo systemctl enable redis
```

### 2. Redis Configuration

#### Start Redis Server
```bash
# Ubuntu/Debian
sudo systemctl start redis-server
sudo systemctl enable redis-server

# macOS
brew services start redis

# Manual start (all systems)
redis-server --daemonize yes
```

#### Verify Redis Installation
```bash
redis-cli ping
# Expected output: PONG

# Test DB 15 access (used by Agent Symphony)
redis-cli -n 15 ping
# Expected output: PONG
```

### 3. Claude CLI Installation

#### Install Claude Code CLI
```bash
# Install using npm
npm install -g @anthropic-ai/claude-code

# Alternative: Native installer (Beta)
curl -fsSL https://claude.ai/install.sh | bash
```

#### Configure Claude
```bash
# IMPORTANT: Unset API key to use Max plan
unset ANTHROPIC_API_KEY

# Login to Claude
claude login
# Follow prompts to authenticate

# Verify installation
claude --version

# Run diagnostic check
claude doctor
```

### 4. Agent Symphony Installation

#### Clone Repository
```bash
git clone https://github.com/veetil/agent-symphony.git
cd agent-symphony
```

#### Create Python Virtual Environment
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

#### Install Python Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 5. Configuration Setup

#### Copy Configuration Templates
```bash
# Copy example configurations
cp configs/example_implementation_agent_config.yaml my_implementation_config.yaml
cp configs/example_review_agent_config.yaml my_review_config.yaml

# Edit configs as needed
nano my_implementation_config.yaml
```

### 6. Environment Configuration

#### Set Environment Variables
```bash
# Add to ~/.bashrc or ~/.zshrc
export AGENT_SYMPHONY_HOME=/path/to/agent-symphony
export REDIS_HOST=localhost
export REDIS_PORT=6379
export REDIS_DB=15
# Note: Do NOT set CLAUDE_API_KEY if using Max plan
# export CLAUDE_API_KEY=your_api_key_here  # Only for API usage
```

#### Create Workspace Directories
```bash
# Create temporary workspace
mkdir -p /tmp/expt_polling_1
chmod 755 /tmp/expt_polling_1
```

## Configuration

### Agent Configuration Files

#### Implementation Agent Configuration
Create `~/.agent_symphony/configs/implementation_agent_config.yaml`:
```yaml
agent_id: implementation_agent
model: claude-3-opus-20240229
temperature: 0.1
max_tokens: 4000
polling:
  enabled: true
  interval: 3
  check_file: ~/.claude_token_check
workspace: /tmp/expt_polling_1/
system_prompt: |
  You are an Implementation Agent responsible for executing coding and implementation tasks.
  Focus on producing high-quality, functional code with proper documentation.
```

#### Process Evaluation Agent Configuration  
Create `~/.agent_symphony/configs/review_agent_config.yaml`:
```yaml
agent_id: review_agent
model: claude-3-opus-20240229  
temperature: 0.1
max_tokens: 4000
polling:
  enabled: true
  interval: 3
  check_file: ~/.claude_token_check
workspace: /tmp/expt_polling_1/
system_prompt: |
  You are a Process Evaluation (PE) Agent responsible for reviewing and evaluating
  the Implementation Agent's work. Provide constructive feedback and control
  workflow termination based on quality criteria.
```

### Redis Configuration

#### Configure Redis for Agent Symphony
Add to `/etc/redis/redis.conf` (or appropriate config file):
```
# Enable multiple databases (default is usually sufficient)
databases 16

# Set appropriate memory limits
maxmemory 1gb
maxmemory-policy allkeys-lru

# Enable persistence for session data
save 900 1
save 300 10
save 60 10000
```

Restart Redis after configuration changes:
```bash
sudo systemctl restart redis-server
```

## Verification

### 1. System Component Tests

#### Test Redis Connection
```bash
python3 -c "
import redis
r = redis.Redis(host='localhost', port=6379, db=15)
print('Redis DB 15:', r.ping())
"
```

#### Test Claude CLI
```bash
echo "Test prompt" | claude
```

#### Test Python Environment
```bash
python3 -c "
import sys
print('Python version:', sys.version)
import redis, yaml, json
print('Required packages: OK')
"
```

### 2. Agent Symphony Test Run

#### Basic System Test
```bash
cd /path/to/agent-symphony
source venv/bin/activate

python3 run.py \
  --coder-config configs/example_coder_agent_config.yaml \
  --pe-config configs/example_process_evaluation_agent_config.yaml \
  --verbose
```

#### Expected Output
```
[INFO] Redis DB 15 connection: OK
[INFO] Implementation Agent initialized
[INFO] Process Evaluation Agent initialized  
[INFO] System ready for orchestration
```

## Troubleshooting

### Common Installation Issues

#### Redis Connection Issues
```bash
# Check Redis status
sudo systemctl status redis-server

# Test Redis connectivity
redis-cli -h localhost -p 6379 -n 15 ping

# Check Redis logs
sudo tail -f /var/log/redis/redis-server.log
```

#### Python Dependencies
```bash
# If pip install fails, try:
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt --no-cache-dir

# Check virtual environment
which python3
pip list | grep redis
```

#### Claude CLI Issues
```bash
# Verify Claude CLI installation
claude --help

# Check API key configuration
claude auth status

# Test basic functionality
echo "Hello" | claude --model claude-3-haiku-20240307
```

#### Permission Issues
```bash
# Fix workspace permissions
sudo chown -R $USER:$USER /tmp/expt_polling_1/
chmod 755 /tmp/expt_polling_1/

# Fix hook directory permissions
chmod 755 ~/.claude/hooks/
chmod +x ~/.claude/hooks/* 2>/dev/null || true
```

### Performance Optimization

#### Redis Optimization
```bash
# Check Redis memory usage
redis-cli info memory

# Monitor Redis activity during operation
redis-cli -n 15 monitor
```

#### System Resource Monitoring
```bash
# Monitor during agent execution
htop
iostat 1
df -h /tmp/
```

## Advanced Installation

### Production Deployment

#### Systemd Service Setup
Create `/etc/systemd/system/agent-symphony.service`:
```ini
[Unit]
Description=Agent Symphony Orchestration System
After=redis.service

[Service]
Type=simple
User=agent-symphony
WorkingDirectory=/opt/agent-symphony
ExecStart=/opt/agent-symphony/venv/bin/python3 src/parallel_orchestrator/main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### Development Environment

#### Development Dependencies
```bash
pip install -r requirements-dev.txt
pre-commit install
```

#### Testing Setup
```bash
# Run test suite
python3 -m pytest tests/

# Run integration tests
python3 -m pytest tests/integration/
```

## Support and Maintenance

### Log File Locations
- System logs: `symphony.log`
- Conversation logs: `/tmp/expt_polling_1/*_conversation.jsonl`
- Redis logs: `/var/log/redis/redis-server.log`
- Claude CLI logs: `~/.claude/logs/`

### Regular Maintenance
- Clear old session data: `rm -rf /tmp/expt_polling_1/session_*`
- Monitor Redis memory usage
- Update Claude CLI regularly
- Review and rotate log files

### Getting Help
- Check documentation in the repository
- Review troubleshooting sections
- Create issues for installation problems
- Consult system administrator for production deployments

## Next Steps

After successful installation:
1. Review the [USAGE.md](USAGE.md) guide for operational instructions
2. Examine [ARCHITECTURE.md](ARCHITECTURE.md) for system understanding
3. Try the examples in the `configs/` directory
4. Configure custom agents for your specific use cases

The Process Evaluation (PE) Agent system is now ready to coordinate with Implementation Agents for high-quality task execution and evaluation workflows.