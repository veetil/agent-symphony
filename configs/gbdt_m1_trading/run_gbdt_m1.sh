#!/bin/bash

# Run script for GBDT M1 Trading Library Development

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Configuration
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
PROJECT_ROOT="$SCRIPT_DIR/../../.."
CONFIG_DIR="$SCRIPT_DIR"
WORKSPACE="/tmp/gbdt_m1_trading_$(date +%Y%m%d_%H%M%S)"

echo -e "${BLUE}=== GBDT M1 Trading Library - PE-Coder v2 ===${NC}"
echo -e "${GREEN}Workspace: $WORKSPACE${NC}"
echo

# Check prerequisites
echo -e "${YELLOW}Checking prerequisites...${NC}"

# Check Redis
if ! pgrep -x "redis-server" > /dev/null; then
    echo -e "${RED}Error: Redis server is not running${NC}"
    echo "Please start Redis: redis-server"
    exit 1
fi

# Check Claude CLI
if ! command -v claude &> /dev/null; then
    echo -e "${RED}Error: Claude CLI not found${NC}"
    echo "Please install: pip install claude-cli"
    exit 1
fi

echo -e "${GREEN}✓ All prerequisites met${NC}"
echo

# Create workspace directory
mkdir -p "$WORKSPACE"

# Copy task.md to workspace
cp "$CONFIG_DIR/task.md" "$WORKSPACE/"

# Clear Redis (optional)
if [[ "$1" == "--clear-redis" ]]; then
    echo -e "${YELLOW}Clearing Redis state...${NC}"
    redis-cli -n 15 FLUSHDB > /dev/null
    echo -e "${GREEN}✓ Redis cleared${NC}"
    echo
fi

# Run the orchestrator
echo -e "${BLUE}Starting PE-Coder v2 with GBDT M1 Trading configuration...${NC}"
echo -e "${YELLOW}This will develop a high-performance GBDT library optimized for Apple M1${NC}"
echo

# Add unbuffer if available for better output
if command -v unbuffer &> /dev/null; then
    CMD_PREFIX="unbuffer"
else
    CMD_PREFIX=""
fi

# Execute with monitoring and polling features enabled
$CMD_PREFIX python3 "$PROJECT_ROOT/pe_coder_v2/src2/parallel_orchestrator/main.py" \
    --enable-monitor \
    --enable-polling \
    --verbose \
    --coder-config "$CONFIG_DIR/coder_agent_config.yaml" \
    --pe-config "$CONFIG_DIR/pe_agent_config.yaml" \
    --workspace "$WORKSPACE" \
    --clear-redis 2>&1 | tee "$WORKSPACE/execution.log"

# Check execution status
if [ ${PIPESTATUS[0]} -eq 0 ]; then
    echo
    echo -e "${GREEN}=== Execution completed successfully ===${NC}"
    echo -e "${BLUE}Workspace: $WORKSPACE${NC}"
    echo -e "${BLUE}Logs: $WORKSPACE/execution.log${NC}"
    echo
    echo -e "${YELLOW}Key artifacts to check:${NC}"
    echo "  - Core C++ implementation: $WORKSPACE/src/"
    echo "  - Python bindings: $WORKSPACE/python/"
    echo "  - Benchmarks: $WORKSPACE/benchmarks/"
    echo "  - Examples: $WORKSPACE/examples/"
    echo
else
    echo
    echo -e "${RED}=== Execution failed ===${NC}"
    echo -e "Check logs at: $WORKSPACE/execution.log"
    exit 1
fi