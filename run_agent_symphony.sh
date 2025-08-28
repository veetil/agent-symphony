#!/bin/bash

# Agent Symphony Run Script
# Monitor, JSON enforcement, and polling are enabled by default
# Add --disable-monitor, --disable-json-enforcement, or --disable-polling to turn off

unbuffer python3 run.py \
  --coder-config configs/coder_agent_config.yaml \
  --pe-config configs/pe_agent_config.yaml \
  --verbose \
  2>&1 | tee output.log

# Notes:
# - Monitor is enabled by default (use --disable-monitor to turn off)
# - JSON enforcement is enabled by default (use --disable-json-enforcement to turn off)
# - Polling is enabled by default (use --disable-polling to turn off)
# - Redis clearing is enabled by default (use --keep-redis-data to preserve existing data)