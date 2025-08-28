#!/bin/bash

# Test run command - all advanced features are now enabled by default
unbuffer python3 run.py \
  --verbose \
  --coder-config configs/gbdt_m1_trading/coder_agent_config.yaml \
  --process-evaluation-config configs/gbdt_m1_trading/pe_agent_config.yaml \
  2>&1 | tee work3.log