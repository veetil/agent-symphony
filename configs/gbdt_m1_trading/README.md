# GBDT M1 Trading Library Configuration

This configuration sets up PE-Coder v2 to develop a high-performance gradient boosted decision tree (GBDT) library optimized for Apple M1 processors, specifically for financial futures trading.

## Overview

- **Coder Agent**: Implements the GBDT library with M1-specific optimizations
- **PE Agent**: Acts as a Process Evaluation expert, providing:
  - Background research on M1 optimization techniques
  - Proactive error detection and correction
  - Performance optimization guidance
  - Process feedback throughout development

## Key Features

1. **M1 Architecture Optimization**:
   - ARM64 NEON SIMD instructions
   - Unified memory architecture
   - Cache-optimized data structures
   - Parallel tree construction

2. **Financial Trading Focus**:
   - Sub-millisecond prediction latency
   - Support for tick-by-tick data
   - Custom loss functions for trading
   - Time-series feature engineering

3. **Process Evaluation**:
   - Continuous monitoring of implementation
   - Early intervention for suboptimal approaches
   - Research-backed optimization suggestions
   - Performance benchmarking guidance

## Running the Configuration

### Quick Start

```bash
# From the config directory
./run_gbdt_m1.sh

# To clear previous state
./run_gbdt_m1.sh --clear-redis
```

### Manual Execution

```bash
python3 pe_coder_v2/src2/parallel_orchestrator/main.py \
  --enable-monitor \
  --enable-polling \
  --verbose \
  --coder-config pe_coder_v2/configs/gbdt_m1_trading/coder_agent_config.yaml \
  --pe-config pe_coder_v2/configs/gbdt_m1_trading/pe_agent_config.yaml \
  --clear-redis 2>&1 | tee gbdt_m1_output.log
```

## Configuration Files

1. **coder_agent_config.yaml**: Defines the Coder agent's task and expertise
2. **pe_agent_config.yaml**: Configures the Process Evaluation agent
3. **task.md**: Detailed technical requirements and specifications
4. **run_gbdt_m1.sh**: Convenience script for execution

## Expected Outputs

The system will produce:

1. **Core C++ Library** (`src/`):
   - M1-optimized GBDT implementation
   - NEON SIMD vectorization
   - Parallel tree construction

2. **Python Bindings** (`python/`):
   - Zero-copy NumPy integration
   - Scikit-learn compatible API
   - Async prediction support

3. **Benchmarks** (`benchmarks/`):
   - Latency measurements
   - Throughput tests
   - Comparison with XGBoost/LightGBM

4. **Examples** (`examples/`):
   - Financial futures trading strategies
   - Real-time prediction demos

## Performance Targets

- **Prediction Latency**: <100 microseconds
- **Training Speed**: >100k samples/second
- **Throughput**: >1M predictions/second
- **Memory Efficiency**: <2x dataset size

## Monitoring Progress

Watch the real-time execution:
```bash
tail -f /tmp/gbdt_m1_trading_*/execution.log
```

Check agent conversations:
```bash
# Coder's work
cat /tmp/gbdt_m1_trading_*/coder_agent_conversation.jsonl | jq .

# PE's evaluations
cat /tmp/gbdt_m1_trading_*/pe_agent_conversation.jsonl | jq .
```

## Customization

To adapt for different tasks:

1. Edit `coder_agent_config.yaml` task section
2. Update `pe_agent_config.yaml` focus areas
3. Modify `task.md` with new requirements
4. Run with updated configs

## Troubleshooting

If execution fails:

1. Ensure Redis is running: `redis-server`
2. Check Claude CLI auth: `claude login`
3. Clear Redis state: `redis-cli -n 15 FLUSHDB`
4. Check logs in workspace directory