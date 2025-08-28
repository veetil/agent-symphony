#!/usr/bin/env python3
"""
Simple monitoring dashboard for the PE-Coder system.
Provides real-time visibility into queue states, agent status, and system health.
"""

import asyncio
import sys
import json
import argparse
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional

# Import monitoring modules
from .redis_monitor import RedisQueueMonitor
from .flow_tracker import FlowTracker
from .agent_logger import AgentLogger


class MonitorDashboard:
    """Real-time monitoring dashboard for PE-Coder system"""
    
    def __init__(self, redis_client=None):
        self.redis_client = redis_client
        self.monitor = None
        self.flow_tracker = FlowTracker()
        self.refresh_interval = 5  # seconds
        self.running = False
        
    async def initialize(self):
        """Initialize dashboard components"""
        if self.redis_client:
            self.monitor = RedisQueueMonitor(self.redis_client)
        else:
            # Try to import and create Redis client
            try:
                from models.redis_client import RedisClient
                self.redis_client = RedisClient()
                await self.redis_client.connect()
                self.monitor = RedisQueueMonitor(self.redis_client)
            except ImportError:
                print("[Dashboard] Warning: Redis client not available, queue monitoring disabled")
                
    async def display_dashboard(self):
        """Display monitoring dashboard with real-time updates"""
        await self.initialize()
        self.running = True
        
        # Clear screen
        print("\033[2J\033[H")
        
        while self.running:
            try:
                # Clear screen and move cursor to top
                print("\033[2J\033[H")
                
                # Header
                print("="*80)
                print(f"PE-CODER MONITORING DASHBOARD - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                print("="*80)
                
                # Queue Report
                if self.monitor:
                    report = await self.monitor.get_queue_report()
                    print(report)
                else:
                    print("\n[Queue Monitoring Unavailable]")
                
                # Active Flows
                print("\nActive Flows:")
                active_flows = self.flow_tracker.get_active_flows()
                if active_flows:
                    for flow in active_flows[:10]:  # Show max 10 active flows
                        agents = ', '.join(flow.get('agents_involved', [])) or 'none'
                        priority = flow.get('current_priority', 'N/A')
                        print(f"  - {flow['flow_id']}: {flow['type']} (Priority: {priority}, Agents: {agents})")
                else:
                    print("  No active flows")
                    
                # Recent Logs
                print("\nRecent Activity:")
                self._display_recent_logs()
                
                # System Health
                print("\nSystem Health:")
                await self._display_system_health()
                    
                print("\n" + "="*80)
                print(f"Press Ctrl+C to exit | Refreshing every {self.refresh_interval} seconds...")
                
                await asyncio.sleep(self.refresh_interval)
                
            except KeyboardInterrupt:
                print("\nExiting dashboard...")
                self.running = False
                break
            except Exception as e:
                print(f"Dashboard error: {e}")
                await asyncio.sleep(self.refresh_interval)
                
    def _display_recent_logs(self):
        """Display recent log entries from agents"""
        log_dir = Path("./logs")
        if not log_dir.exists():
            print("  [No logs directory found]")
            return
            
        # Check for recent PE logs
        pe_log = log_dir / f"pe_{datetime.now().strftime('%Y%m%d')}.log"
        if pe_log.exists():
            try:
                with open(pe_log, 'r') as f:
                    lines = f.readlines()
                    recent_pe = lines[-3:] if len(lines) >= 3 else lines
                    for line in recent_pe:
                        # Truncate long lines
                        line = line.strip()[:100]
                        if line:
                            print(f"  [PE] {line}")
            except Exception as e:
                print(f"  [PE] Error reading logs: {e}")
                        
        # Check for recent Coder logs
        coder_log = log_dir / f"coder_{datetime.now().strftime('%Y%m%d')}.log"
        if coder_log.exists():
            try:
                with open(coder_log, 'r') as f:
                    lines = f.readlines()
                    recent_coder = lines[-3:] if len(lines) >= 3 else lines
                    for line in recent_coder:
                        # Truncate long lines
                        line = line.strip()[:100]
                        if line:
                            print(f"  [CODER] {line}")
            except Exception as e:
                print(f"  [CODER] Error reading logs: {e}")
                
    async def _display_system_health(self):
        """Display system health indicators"""
        health_indicators = []
        
        # Check for stuck tasks
        if self.monitor:
            stuck_tasks = await self.monitor.get_stuck_tasks()
            if stuck_tasks:
                health_indicators.append(f"⚠️  {len(stuck_tasks)} stuck tasks detected")
            else:
                health_indicators.append("✅ No stuck tasks")
                
            # Check queue state
            state = await self.monitor._capture_queue_state()
            
            # Check dead letter queues
            dead_letter_count = state['summary'].get('total_dead_letter', 0)
            if dead_letter_count > 0:
                health_indicators.append(f"⚠️  {dead_letter_count} tasks in dead letter queues")
            else:
                health_indicators.append("✅ Dead letter queues empty")
                
            # Check processing queues
            processing_count = state['summary'].get('total_processing', 0)
            if processing_count > 10:
                health_indicators.append(f"⚠️  High processing load: {processing_count} tasks")
            else:
                health_indicators.append(f"✅ Normal processing load: {processing_count} tasks")
                
        else:
            health_indicators.append("❓ Queue monitoring unavailable")
            
        # Display health indicators
        for indicator in health_indicators:
            print(f"  {indicator}")
            
    async def analyze_logs(self):
        """Analyze JSONL logs for patterns and statistics"""
        log_dir = Path("./logs")
        
        print("\n" + "="*60)
        print("Log Analysis Report")
        print("="*60)
        
        if not log_dir.exists():
            print("No logs directory found")
            return
        
        for jsonl_file in log_dir.glob("*.jsonl"):
            print(f"\nAnalyzing: {jsonl_file.name}")
            
            events = []
            with open(jsonl_file, 'r') as f:
                for line in f:
                    if line.strip():
                        try:
                            events.append(json.loads(line))
                        except:
                            pass
                            
            if events:
                # Count by level
                levels = {}
                priority_events = []
                timer_events = []
                lifecycle_events = []
                
                for event in events:
                    # Count levels
                    level = event.get('level', 'UNKNOWN')
                    levels[level] = levels.get(level, 0) + 1
                    
                    # Collect priority events
                    if event.get('priority_delta') is not None:
                        priority_events.append(event)
                        
                    # Collect timer events
                    if event.get('event_type') == 'timer_event':
                        timer_events.append(event)
                        
                    # Collect lifecycle events
                    if event.get('event') in ['agent_start', 'agent_stop', 'end_of_task']:
                        lifecycle_events.append(event)
                    
                print(f"  Total events: {len(events)}")
                
                # Level distribution
                print("  Level distribution:")
                for level, count in sorted(levels.items()):
                    print(f"    {level}: {count}")
                    
                # Priority analysis
                if priority_events:
                    print(f"  Priority changes: {len(priority_events)}")
                    avg_delta = sum(e.get('priority_delta', 0) for e in priority_events) / len(priority_events)
                    print(f"    Average delta: {avg_delta:.2f}")
                    
                # Timer analysis
                if timer_events:
                    print(f"  Timer events: {len(timer_events)}")
                    short_timers = sum(1 for e in timer_events if e.get('timer_category') == 'short_timer')
                    long_timers = sum(1 for e in timer_events if e.get('timer_category') == 'long_timer')
                    print(f"    Short timers (≤2 min): {short_timers}")
                    print(f"    Long timers (>2 min): {long_timers}")
                    
                # Lifecycle analysis
                if lifecycle_events:
                    print(f"  Lifecycle events: {len(lifecycle_events)}")
                    
                # Find errors
                errors = [e for e in events if e.get('level') == 'ERROR']
                if errors:
                    print(f"  Errors: {len(errors)}")
                    print("  Recent errors:")
                    for error in errors[-3:]:
                        msg = error.get('message', 'No message')[:80]
                        print(f"    - {msg}")
                        
    async def generate_report(self, output_file: str = None):
        """Generate a comprehensive monitoring report"""
        await self.initialize()
        
        report = {
            'timestamp': datetime.now().isoformat(),
            'queue_state': None,
            'active_flows': [],
            'flow_analysis': {},
            'stuck_tasks': [],
            'health_status': {}
        }
        
        # Queue state
        if self.monitor:
            report['queue_state'] = await self.monitor._capture_queue_state()
            report['stuck_tasks'] = await self.monitor.get_stuck_tasks()
            
        # Active flows
        report['active_flows'] = self.flow_tracker.get_active_flows()
        
        # Flow analysis
        report['flow_analysis'] = self.flow_tracker.analyze_flow_patterns()
        
        # Health status
        if self.monitor:
            state = report['queue_state']
            report['health_status'] = {
                'total_pending': state['summary'].get('total_pending', 0),
                'total_processing': state['summary'].get('total_processing', 0),
                'total_dead_letter': state['summary'].get('total_dead_letter', 0),
                'stuck_task_count': len(report['stuck_tasks']),
                'active_flow_count': len(report['active_flows'])
            }
            
        # Save or print report
        if output_file:
            with open(output_file, 'w') as f:
                json.dump(report, f, indent=2, default=str)
            print(f"Report saved to {output_file}")
        else:
            print(json.dumps(report, indent=2, default=str))
            
        return report
        
    async def monitor_priority_distribution(self):
        """Monitor and display priority distribution over time"""
        await self.initialize()
        
        if not self.monitor:
            print("Queue monitoring not available")
            return
            
        print("\n" + "="*60)
        print("Priority Distribution Monitor")
        print("="*60)
        
        history = []
        
        try:
            while True:
                state = await self.monitor._capture_queue_state()
                priority_summary = state.get('priority_summary', {})
                
                # Add timestamp
                priority_summary['timestamp'] = datetime.now().strftime('%H:%M:%S')
                history.append(priority_summary)
                
                # Keep only last 10 entries
                if len(history) > 10:
                    history.pop(0)
                    
                # Clear and display
                print("\033[2J\033[H")
                print("Priority Distribution Over Time")
                print("-" * 40)
                
                # Display current distribution
                print(f"\nCurrent ({priority_summary['timestamp']}):")
                for priority in ['critical', 'high', 'medium', 'low', 'recurring']:
                    count = priority_summary.get(priority, 0)
                    bar = '█' * min(count, 50)  # Cap at 50 chars
                    print(f"  {priority:10} [{count:3}] {bar}")
                    
                # Display trend
                if len(history) > 1:
                    print("\nTrend (last 10 samples):")
                    for priority in ['critical', 'high', 'medium', 'low']:
                        values = [h.get(priority, 0) for h in history]
                        if any(values):
                            trend = "↑" if values[-1] > values[0] else "↓" if values[-1] < values[0] else "→"
                            print(f"  {priority:10} {trend} (from {values[0]} to {values[-1]})")
                            
                print("\nPress Ctrl+C to exit")
                await asyncio.sleep(5)
                
        except KeyboardInterrupt:
            print("\nStopping priority monitor...")
            
    def set_refresh_interval(self, seconds: int):
        """Set dashboard refresh interval"""
        self.refresh_interval = max(1, seconds)
        print(f"Refresh interval set to {self.refresh_interval} seconds")


async def main():
    """Main entry point for dashboard"""
    parser = argparse.ArgumentParser(description='PE-Coder Monitoring Dashboard')
    parser.add_argument('--dashboard', action='store_true', help='Show live dashboard')
    parser.add_argument('--analyze', action='store_true', help='Analyze logs')
    parser.add_argument('--report', action='store_true', help='Generate monitoring report')
    parser.add_argument('--report-file', type=str, help='Output file for report')
    parser.add_argument('--priority', action='store_true', help='Monitor priority distribution')
    parser.add_argument('--refresh', type=int, default=5, help='Dashboard refresh interval (seconds)')
    
    args = parser.parse_args()
    
    dashboard = MonitorDashboard()
    
    if args.refresh:
        dashboard.set_refresh_interval(args.refresh)
    
    try:
        if args.dashboard:
            await dashboard.display_dashboard()
        elif args.analyze:
            await dashboard.analyze_logs()
        elif args.report:
            await dashboard.generate_report(args.report_file)
        elif args.priority:
            await dashboard.monitor_priority_distribution()
        else:
            parser.print_help()
    except Exception as e:
        print(f"Error: {e}")
    finally:
        # Clean up
        if dashboard.redis_client:
            await dashboard.redis_client.close()


if __name__ == "__main__":
    asyncio.run(main())