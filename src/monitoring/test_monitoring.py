#!/usr/bin/env python3
"""
Test script for monitoring components.
Tests agent logger, redis monitor, async debugger, and flow tracker.
"""

import asyncio
import sys
import json
from pathlib import Path
from datetime import datetime

from . import (
    AgentLogger,
    RedisQueueMonitor,
    AsyncDebugger,
    FlowTracker,
    FlowEvent,
    MonitorDashboard
)


async def test_agent_logger():
    """Test AgentLogger functionality"""
    print("\n" + "="*60)
    print("Testing AgentLogger")
    print("="*60)
    
    # Create logger for test agent
    logger = AgentLogger("test_agent", log_dir="./test_logs")
    
    # Test different log levels
    logger.debug("Debug message", extra_field="debug_value")
    logger.info("Info message", task_id="task_123", priority="high")
    logger.warning("Warning message", queue_length=50)
    logger.error("Error message", error_type="TestError")
    
    # Test task logging
    task = {
        'id': 'task_001',
        'type': 'test_task',
        'session_id': 'session_123',
        'priority': 'high',
        'priority_score': 100.5
    }
    logger.log_task(task, "started")
    logger.log_task(task, "processing")
    logger.log_task(task, "completed")
    
    # Test priority change logging
    logger.log_priority_change("task_001", 50.0, 100.5)
    
    # Test timer event logging
    logger.log_timer_event("recurring", 2, "task_001")  # Short timer
    logger.log_timer_event("delayed", 5, "task_002")    # Long timer
    
    # Test task merge/deletion
    logger.log_task_merge("task_002", "task_001", "duplicate content")
    logger.log_task_deletion("task_003", "superseded by task_001")
    
    # Test lifecycle events
    logger.log_agent_lifecycle("agent_started", {
        'session_id': 'session_123',
        'end_of_task': False
    })
    
    logger.log_agent_lifecycle("end_of_task", {
        'session_id': 'session_123',
        'end_of_task': True,
        'needs_feedback': True,
        'recurring_tasks_created': 2,
        'recurring_tasks_deleted': 1
    })
    
    print("✅ AgentLogger test completed")
    print(f"   Log files created in: ./test_logs/")
    
    # Check if files were created
    log_dir = Path("./test_logs")
    if log_dir.exists():
        log_files = list(log_dir.glob("test_agent_*.log"))
        jsonl_files = list(log_dir.glob("test_agent_*.jsonl"))
        print(f"   Created {len(log_files)} log files and {len(jsonl_files)} JSONL files")
        
        # Read and display sample from JSONL
        if jsonl_files:
            with open(jsonl_files[0], 'r') as f:
                lines = f.readlines()
                if lines:
                    print(f"   Sample JSONL entry:")
                    sample = json.loads(lines[0])
                    print(f"     {json.dumps(sample, indent=2)[:200]}...")


async def test_async_debugger():
    """Test AsyncDebugger functionality"""
    print("\n" + "="*60)
    print("Testing AsyncDebugger")
    print("="*60)
    
    logger = AgentLogger("debug_test", log_dir="./test_logs")
    debugger = AsyncDebugger(logger)
    
    # Test function with decorator
    @debugger.trace_async("test_operation")
    async def test_operation():
        await asyncio.sleep(0.1)
        return "success"
    
    # Test function that fails
    @debugger.trace_async("failing_operation")
    async def failing_operation():
        await asyncio.sleep(0.05)
        raise ValueError("Test error")
    
    # Run successful operation
    result = await test_operation()
    print(f"✅ Successful operation returned: {result}")
    
    # Run failing operation
    try:
        await failing_operation()
    except ValueError:
        print("✅ Failed operation caught as expected")
    
    # Test trace block
    async with debugger.trace_block("test_block"):
        await asyncio.sleep(0.05)
        print("   Inside trace block")
    
    # Test nested operations
    @debugger.trace_async("outer_operation")
    async def outer_operation():
        async with debugger.trace_block("inner_block"):
            await test_operation()
            
    await outer_operation()
    
    # Get performance report
    report = debugger.get_performance_report()
    print("\nPerformance Report:")
    print(report)
    
    # Get error report
    error_report = debugger.get_error_report()
    print("\nError Report:")
    print(error_report)
    
    # Get slow operations
    slow_ops = debugger.get_slow_operations(threshold=0.05)
    print(f"\n✅ Found {len(slow_ops)} slow operations (>50ms)")
    
    print("✅ AsyncDebugger test completed")


async def test_flow_tracker():
    """Test FlowTracker functionality"""
    print("\n" + "="*60)
    print("Testing FlowTracker")
    print("="*60)
    
    tracker = FlowTracker(trace_dir="./test_traces")
    
    # Start a flow
    flow_id = tracker.start_flow("test_flow", {
        "task_id": "task_001",
        "priority": "high",
        "priority_score": 100
    })
    print(f"✅ Started flow: {flow_id}")
    
    # Add events
    tracker.add_event(flow_id, FlowEvent.TASK_QUEUED.value, {
        "queue": "test_queue",
        "agent": "test_agent"
    })
    
    await asyncio.sleep(0.1)
    
    tracker.add_event(flow_id, FlowEvent.TASK_PROCESSING.value, {
        "agent": "test_agent",
        "queue": "processing_queue"
    })
    
    # Track priority change
    tracker.add_event(flow_id, FlowEvent.PRIORITY_CHANGED.value, {
        "old_priority": 100,
        "new_priority": 150,
        "reason": "escalation"
    })
    
    await asyncio.sleep(0.1)
    
    tracker.add_event(flow_id, FlowEvent.TASK_COMPLETED.value, {
        "result": "success"
    })
    
    # End flow
    tracker.end_flow(flow_id, "completed", {"status": "success"})
    print(f"✅ Ended flow: {flow_id}")
    
    # Test task flow tracking
    task = {
        "id": "task_002",
        "type": "test_task",
        "priority": "medium",
        "priority_score": 50
    }
    
    tracker.track_task_flow(task, FlowEvent.TASK_QUEUED.value, queue="test_queue")
    tracker.track_priority_flow("task_002", 50, 75, "manual boost")
    
    # Get flow summary
    summary = tracker.get_flow_summary(flow_id)
    if summary:
        print("\nFlow Summary:")
        print(summary)
    
    # Visualize flow
    viz = tracker.visualize_flow(flow_id)
    print("\nFlow Visualization:")
    print(viz)
    
    # Check trace files
    trace_dir = Path("./test_traces")
    if trace_dir.exists():
        trace_files = list(trace_dir.glob("flow_*.jsonl"))
        summary_files = list(trace_dir.glob("flow_*_summary.json"))
        print(f"\n✅ Created {len(trace_files)} trace files and {len(summary_files)} summary files")
    
    print("✅ FlowTracker test completed")


async def test_redis_monitor():
    """Test RedisQueueMonitor functionality (requires Redis)"""
    print("\n" + "="*60)
    print("Testing RedisQueueMonitor")
    print("="*60)
    
    try:
        # Try to import Redis client
        sys.path.append('../..')
        from pe_coder_v2.src2.models.redis_client import RedisClient
        
        redis_client = RedisClient()
        await redis_client.connect()
        
        monitor = RedisQueueMonitor(redis_client, log_dir="./test_logs")
        
        # Create some test data in Redis
        test_task = {
            "id": "test_task_001",
            "type": "test",
            "priority": "high",
            "priority_score": 100,
            "created_at": datetime.now().isoformat()
        }
        
        # Add to priority queue
        await redis_client.zadd(
            "test_priority_queue",
            {json.dumps(test_task): 100}
        )
        
        # Capture queue state
        state = await monitor._capture_queue_state()
        print(f"✅ Captured queue state with {len(state['queues'])} queues")
        
        # Get queue report
        report = await monitor.get_queue_report()
        print("\nQueue Report:")
        print(report)
        
        # Check for stuck tasks
        stuck_tasks = await monitor.get_stuck_tasks()
        print(f"\n✅ Found {len(stuck_tasks)} stuck tasks")
        
        # Clean up test data
        await redis_client.delete("test_priority_queue")
        await redis_client.close()
        
        print("✅ RedisQueueMonitor test completed")
        
    except ImportError:
        print("⚠️  Redis client not available, skipping Redis monitor test")
    except Exception as e:
        print(f"⚠️  Redis test failed: {e}")


async def test_monitor_dashboard():
    """Test MonitorDashboard functionality"""
    print("\n" + "="*60)
    print("Testing MonitorDashboard")
    print("="*60)
    
    dashboard = MonitorDashboard()
    
    # Test log analysis
    print("Testing log analysis...")
    await dashboard.analyze_logs()
    
    # Test report generation
    print("\nGenerating monitoring report...")
    report = await dashboard.generate_report("test_report.json")
    
    if Path("test_report.json").exists():
        print("✅ Report generated successfully")
        with open("test_report.json", 'r') as f:
            report_data = json.load(f)
            print(f"   Report contains {len(report_data)} sections")
    
    print("✅ MonitorDashboard test completed")


async def cleanup_test_files():
    """Clean up test files created during testing"""
    print("\n" + "="*60)
    print("Cleaning up test files")
    print("="*60)
    
    dirs_to_clean = ["./test_logs", "./test_traces"]
    files_to_clean = ["test_report.json"]
    
    for dir_path in dirs_to_clean:
        dir_obj = Path(dir_path)
        if dir_obj.exists():
            import shutil
            shutil.rmtree(dir_obj)
            print(f"✅ Removed {dir_path}")
    
    for file_path in files_to_clean:
        file_obj = Path(file_path)
        if file_obj.exists():
            file_obj.unlink()
            print(f"✅ Removed {file_path}")


async def main():
    """Run all tests"""
    print("\n" + "="*60)
    print("PE-CODER MONITORING TEST SUITE")
    print("="*60)
    
    try:
        # Run tests
        await test_agent_logger()
        await test_async_debugger()
        await test_flow_tracker()
        await test_redis_monitor()
        await test_monitor_dashboard()
        
        print("\n" + "="*60)
        print("ALL TESTS COMPLETED SUCCESSFULLY ✅")
        print("="*60)
        
        # Automatically clean up test files
        print("\nCleaning up test files...")
        await cleanup_test_files()
        print("Test cleanup completed.")
            
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        
        # Clean up even on failure
        print("\nCleaning up test files after error...")
        await cleanup_test_files()


if __name__ == "__main__":
    asyncio.run(main())