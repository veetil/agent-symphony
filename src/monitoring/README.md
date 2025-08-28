# PE-Coder Monitoring System

## Overview

The monitoring system provides comprehensive logging, tracking, and debugging capabilities for the PE-Coder distributed system. It implements Step 4 from the plan-prototype/4.md specification.

## Components

### 1. AgentLogger (`agent_logger.py`)
Dedicated logging for each agent with structured JSONL output.

**Features:**
- Separate log files per agent (pe_YYYYMMDD.log, coder_YYYYMMDD.log)
- Structured JSONL logging for analysis
- Priority level tracking in logs
- Task merging and deletion event logging
- Timer event distinction (2-minute vs 5-minute)
- Rotating file handlers (10MB max, 5 backups)

**Usage:**
```python
from monitoring import AgentLogger

logger = AgentLogger("pe", log_dir="./logs")
logger.log_task(task, "started")
logger.log_priority_change("task_001", 50.0, 100.0)
logger.log_timer_event("recurring", 2, "task_001")
```

### 2. RedisQueueMonitor (`redis_monitor.py`)
Monitors Redis queue states and detects issues.

**Features:**
- Periodic state capture of all queues
- Priority distribution tracking
- Alert system for queue backlogs
- Dead letter queue monitoring
- Stuck task detection
- Human-readable reports

**Usage:**
```python
from monitoring import RedisQueueMonitor

monitor = RedisQueueMonitor(redis_client)
await monitor.start_monitoring()  # Start periodic monitoring
report = await monitor.get_queue_report()  # Get current report
stuck_tasks = await monitor.get_stuck_tasks()  # Check for stuck tasks
```

### 3. AsyncDebugger (`async_debugger.py`)
Debug and trace async operations with performance monitoring.

**Features:**
- Decorator for tracing async functions
- Context manager for code blocks
- Performance timing and statistics
- Operation stack tracking
- Success/failure logging
- Slow operation detection

**Usage:**
```python
from monitoring import AsyncDebugger

debugger = AsyncDebugger(logger)

@debugger.trace_async("process_task")
async def process_task(task):
    async with debugger.trace_block("validation"):
        await validate(task)
    return result

# Get reports
print(debugger.get_performance_report())
print(debugger.get_error_report())
```

### 4. FlowTracker (`flow_tracker.py`)
Track work flow through the distributed system.

**Features:**
- End-to-end flow tracking
- Priority flow analysis
- Event logging for each flow
- Flow visualization
- Pattern analysis
- Queue time tracking

**Usage:**
```python
from monitoring import FlowTracker, FlowEvent

tracker = FlowTracker()

# Start tracking a flow
flow_id = tracker.start_flow("task_processing", {"task_id": "001"})

# Add events
tracker.add_event(flow_id, FlowEvent.TASK_QUEUED.value, {"queue": "pe_tasks"})
tracker.add_event(flow_id, FlowEvent.PRIORITY_CHANGED.value, {
    "old_priority": 50,
    "new_priority": 100
})

# End flow
tracker.end_flow(flow_id, "completed")

# Get visualization
print(tracker.visualize_flow(flow_id))
```

### 5. MonitorDashboard (`monitor_dashboard.py`)
Real-time monitoring dashboard with multiple views.

**Features:**
- Live dashboard with auto-refresh
- Queue statistics display
- Active flow tracking
- System health indicators
- Log analysis
- Priority distribution monitoring
- Report generation

**Usage:**
```bash
# Live dashboard
python monitor_dashboard.py --dashboard

# Analyze logs
python monitor_dashboard.py --analyze

# Generate report
python monitor_dashboard.py --report --report-file monitoring_report.json

# Monitor priority distribution
python monitor_dashboard.py --priority

# Custom refresh interval
python monitor_dashboard.py --dashboard --refresh 10
```

## Key Features Implemented

### Priority Tracking
- All components track and log task priorities
- Priority distribution monitoring in queues
- Priority change events tracked in flows
- Priority-based alerting thresholds

### Timer Distinction
- Short timers (≤2 minutes) vs long timers (>2 minutes)
- Timer events logged with category
- Timer type tracking in flows

### Task Lifecycle Events
- Task merging events
- Task deletion/supersession events
- End-of-task events
- Recurring task creation/deletion

### Performance Monitoring
- Async operation timing
- Queue processing times
- Flow duration tracking
- Slow operation detection

### Alert System
- Queue backlog alerts (>50 tasks)
- Excessive recurring tasks (>20)
- Dead letter queue growth (>10)
- Stuck task detection (>10 minutes)

## Testing

Run the test suite to verify all components:

```bash
cd pe_coder_v2/src2/monitoring
python test_monitoring.py
```

The test suite covers:
- AgentLogger functionality
- AsyncDebugger tracing
- FlowTracker operations
- RedisQueueMonitor (if Redis available)
- MonitorDashboard features

## Integration with Agents

To integrate monitoring with existing agents:

```python
from monitoring import AgentLogger, AsyncDebugger, FlowTracker

class MonitoredAgent:
    def __init__(self, agent_type: str):
        self.logger = AgentLogger(agent_type)
        self.debugger = AsyncDebugger(self.logger)
        self.flow_tracker = FlowTracker()
    
    @AsyncDebugger.trace_async("process_task")
    async def process_task(self, task):
        # Start flow tracking
        flow_id = self.flow_tracker.start_flow("task_processing", {
            "task_id": task['id'],
            "priority": task.get('priority')
        })
        
        try:
            # Log task start
            self.logger.log_task(task, "started")
            
            # Process task...
            result = await self._execute(task)
            
            # Log completion
            self.logger.log_task(task, "completed")
            self.flow_tracker.end_flow(flow_id, "success")
            
            return result
        except Exception as e:
            self.logger.error(f"Task failed: {e}")
            self.flow_tracker.end_flow(flow_id, "failed")
            raise
```

## Directory Structure

```
pe_coder_v2/src2/monitoring/
├── __init__.py              # Module exports
├── agent_logger.py          # Agent-specific logging
├── redis_monitor.py         # Redis queue monitoring
├── async_debugger.py        # Async operation debugging
├── flow_tracker.py          # Distributed flow tracking
├── monitor_dashboard.py     # Real-time dashboard
├── test_monitoring.py       # Test suite
└── README.md               # This file

Generated directories:
├── logs/                   # Log files (created at runtime)
│   ├── pe_YYYYMMDD.log
│   ├── pe_YYYYMMDD.jsonl
│   ├── coder_YYYYMMDD.log
│   ├── coder_YYYYMMDD.jsonl
│   └── queue_state_YYYYMMDD.jsonl
└── traces/                 # Flow traces (created at runtime)
    ├── flow_*.jsonl
    └── flow_*_summary.json
```

## Configuration

### Alert Thresholds
Modify thresholds in RedisQueueMonitor:
```python
monitor.set_alert_threshold('queue_backlog', 100)  # Default: 50
monitor.set_alert_threshold('recurring_tasks', 30)  # Default: 20
monitor.set_alert_threshold('dead_letter', 20)      # Default: 10
monitor.set_alert_threshold('stuck_processing', 10) # Default: 5
```

### Dashboard Refresh
```python
dashboard.set_refresh_interval(10)  # Default: 5 seconds
```

### Log Rotation
Configured in AgentLogger:
- Max file size: 10MB
- Backup count: 5
- Automatic rotation when size exceeded

## Performance Considerations

- Log files use rotating handlers to prevent disk space issues
- JSONL format enables efficient streaming analysis
- Async operations minimize performance impact
- Configurable monitoring intervals
- Selective event tracking to reduce overhead

## Future Enhancements

- Prometheus metrics export
- Web-based dashboard UI
- Email/Slack alerting
- Log aggregation service
- Distributed tracing integration
- Machine learning for anomaly detection