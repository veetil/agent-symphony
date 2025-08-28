"""
Redis queue monitor for periodic state capture and alerting.
Monitors priority queues, tracks distribution, and detects stuck tasks.
"""

import asyncio
import json
from typing import Dict, Any, List, Optional
from datetime import datetime
from pathlib import Path


class RedisQueueMonitor:
    """Monitor and log Redis queue states periodically"""
    
    def __init__(self, redis_client, log_dir: str = "./logs"):
        self.redis_client = redis_client
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        self.state_log = self.log_dir / f"queue_state_{datetime.now().strftime('%Y%m%d')}.jsonl"
        self.monitoring = False
        self.monitor_interval = 10  # seconds
        
        # Queues to monitor (updated for priority system)
        self.queues = [
            "pe_priority_tasks", "pe_processing", "pe_dead_letter",
            "coder_priority_tasks", "coder_processing", "coder_dead_letter",
            "pe_tasks", "coder_tasks"  # Legacy queues
        ]
        
        # Priority queue names for special handling
        self.priority_queues = ["pe_priority_tasks", "coder_priority_tasks"]
        
        # Alert thresholds
        self.alert_thresholds = {
            'queue_backlog': 50,
            'recurring_tasks': 20,
            'dead_letter': 10,
            'stuck_processing': 5
        }
        
    async def start_monitoring(self):
        """Start periodic queue monitoring"""
        self.monitoring = True
        print(f"[Monitor] Started Redis queue monitoring (interval: {self.monitor_interval}s)")
        
        while self.monitoring:
            try:
                state = await self._capture_queue_state()
                await self._log_state(state)
                await self._check_alerts(state)
                
            except Exception as e:
                print(f"[Monitor] Error capturing state: {e}")
                
            await asyncio.sleep(self.monitor_interval)
            
    async def stop_monitoring(self):
        """Stop monitoring"""
        self.monitoring = False
        print("[Monitor] Stopped Redis queue monitoring")
        
    async def _capture_queue_state(self) -> Dict[str, Any]:
        """Capture current state of all queues"""
        state = {
            "timestamp": datetime.now().isoformat(),
            "queues": {},
            "summary": {},
            "priority_summary": {}
        }
        
        total_tasks = 0
        total_processing = 0
        total_dead = 0
        priority_totals = {
            'critical': 0,
            'high': 0,
            'medium': 0,
            'low': 0,
            'recurring': 0
        }
        
        for queue_name in self.queues:
            if queue_name in self.priority_queues:
                # Handle priority queues (sorted sets)
                queue_info = await self._capture_priority_queue(queue_name)
                state["queues"][queue_name] = queue_info
                
                # Update priority totals
                if queue_info.get("priority_distribution"):
                    for priority, count in queue_info["priority_distribution"].items():
                        priority_totals[priority] = priority_totals.get(priority, 0) + count
                        
            else:
                # Handle regular queues (lists)
                queue_info = await self._capture_regular_queue(queue_name)
                state["queues"][queue_name] = queue_info
            
            # Update summary
            if "priority_tasks" in queue_name or "tasks" in queue_name:
                total_tasks += state["queues"][queue_name]["length"]
            elif "processing" in queue_name:
                total_processing += state["queues"][queue_name]["length"]
            elif "dead_letter" in queue_name:
                total_dead += state["queues"][queue_name]["length"]
                
        state["summary"] = {
            "total_pending": total_tasks,
            "total_processing": total_processing,
            "total_dead_letter": total_dead,
            "total_all": total_tasks + total_processing + total_dead
        }
        
        state["priority_summary"] = priority_totals
        
        return state
        
    async def _capture_priority_queue(self, queue_name: str) -> Dict[str, Any]:
        """Capture state of a priority queue (sorted set)"""
        length = await self.redis_client.zcard(queue_name)
        
        queue_info = {
            "length": length,
            "type": "priority",
            "highest_priority_task": None,
            "lowest_priority_task": None,
            "priority_distribution": {},
            "score_range": None
        }
        
        if length > 0:
            # Get highest priority task
            items = await self.redis_client.zrevrange(queue_name, 0, 0, withscores=True)
            if items:
                task_json, score = items[0]
                task = json.loads(task_json) if isinstance(task_json, str) else task_json
                task['_priority_score'] = score
                queue_info["highest_priority_task"] = task
                
            # Get lowest priority task
            if length > 1:
                items = await self.redis_client.zrange(queue_name, 0, 0, withscores=True)
                if items:
                    task_json, score = items[0]
                    task = json.loads(task_json) if isinstance(task_json, str) else task_json
                    task['_priority_score'] = score
                    queue_info["lowest_priority_task"] = task
            
            # Get priority distribution
            all_items = await self.redis_client.zrevrange(queue_name, 0, -1, withscores=True)
            min_score = float('inf')
            max_score = float('-inf')
            
            for task_json, score in all_items:
                min_score = min(min_score, score)
                max_score = max(max_score, score)
                
                # Categorize by priority
                if score >= 1000:
                    priority = 'critical'
                elif score >= 100:
                    priority = 'high'
                elif score >= 50:
                    priority = 'medium'
                elif score >= 10:
                    priority = 'low'
                else:
                    priority = 'recurring'
                    
                queue_info["priority_distribution"][priority] = \
                    queue_info["priority_distribution"].get(priority, 0) + 1
                    
            queue_info["score_range"] = {"min": min_score, "max": max_score}
                    
        return queue_info
        
    async def _capture_regular_queue(self, queue_name: str) -> Dict[str, Any]:
        """Capture state of a regular queue (list)"""
        length = await self.redis_client.llen(queue_name)
        
        queue_info = {
            "length": length,
            "type": "list",
            "first_task": None,
            "last_task": None,
            "oldest_timestamp": None
        }
        
        if length > 0:
            # Get first task
            items = await self.redis_client.lrange(queue_name, 0, 0)
            if items:
                task = json.loads(items[0]) if isinstance(items[0], str) else items[0]
                queue_info["first_task"] = task
                queue_info["oldest_timestamp"] = task.get('created_at')
                
            # Get last task
            if length > 1:
                items = await self.redis_client.lrange(queue_name, -1, -1)
                if items:
                    task = json.loads(items[0]) if isinstance(items[0], str) else items[0]
                    queue_info["last_task"] = task
                    
        return queue_info
        
    async def _log_state(self, state: Dict[str, Any]):
        """Log queue state to JSONL file"""
        with open(self.state_log, 'a') as f:
            f.write(json.dumps(state) + '\n')
            
    async def _check_alerts(self, state: Dict[str, Any]):
        """Check for alert conditions"""
        alerts = []
        
        # Check for queue backlog
        for queue_name, info in state["queues"].items():
            if ("priority_tasks" in queue_name or "tasks" in queue_name):
                if info["length"] > self.alert_thresholds['queue_backlog']:
                    alerts.append({
                        "type": "high_backlog",
                        "queue": queue_name,
                        "count": info['length'],
                        "threshold": self.alert_thresholds['queue_backlog']
                    })
                
                # Check for too many recurring tasks
                recurring_count = info.get("priority_distribution", {}).get("recurring", 0)
                if recurring_count > self.alert_thresholds['recurring_tasks']:
                    alerts.append({
                        "type": "excessive_recurring",
                        "queue": queue_name,
                        "count": recurring_count,
                        "threshold": self.alert_thresholds['recurring_tasks']
                    })
                
            # Check dead letter queue
            if "dead_letter" in queue_name and info["length"] > self.alert_thresholds['dead_letter']:
                alerts.append({
                    "type": "dead_letter_growing",
                    "queue": queue_name,
                    "count": info['length'],
                    "threshold": self.alert_thresholds['dead_letter']
                })
                
        # Check for stuck processing
        for queue_name, info in state["queues"].items():
            if "processing" in queue_name and info["length"] > self.alert_thresholds['stuck_processing']:
                # Check if tasks are actually stuck (old timestamps)
                if info.get("oldest_timestamp"):
                    try:
                        oldest = datetime.fromisoformat(info["oldest_timestamp"])
                        age_minutes = (datetime.now() - oldest).total_seconds() / 60
                        if age_minutes > 10:  # Task processing for more than 10 minutes
                            alerts.append({
                                "type": "stuck_tasks",
                                "queue": queue_name,
                                "count": info['length'],
                                "oldest_age_minutes": age_minutes
                            })
                    except:
                        pass
                        
        if alerts:
            # Print alerts to console
            print(f"[Monitor] ALERTS detected: {len(alerts)}")
            for alert in alerts:
                print(f"  - {alert['type']}: {alert.get('queue', 'N/A')} ({alert.get('count', 0)} items)")
            
            # Log alerts
            alert_log = {
                "timestamp": datetime.now().isoformat(),
                "type": "alerts",
                "alerts": alerts,
                "alert_count": len(alerts)
            }
            with open(self.state_log, 'a') as f:
                f.write(json.dumps(alert_log) + '\n')
                
    async def get_queue_report(self) -> str:
        """Generate a human-readable queue report"""
        state = await self._capture_queue_state()
        
        report = []
        report.append(f"\n{'='*60}")
        report.append(f"Redis Queue Report - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report.append(f"{'='*60}")
        
        # Summary
        summary = state["summary"]
        report.append(f"\nSummary:")
        report.append(f"  Total Pending:    {summary['total_pending']:>5}")
        report.append(f"  Total Processing: {summary['total_processing']:>5}")
        report.append(f"  Total Dead:       {summary['total_dead_letter']:>5}")
        report.append(f"  Total All:        {summary['total_all']:>5}")
        
        # Priority distribution
        if state.get("priority_summary"):
            report.append(f"\nPriority Distribution:")
            for priority in ['critical', 'high', 'medium', 'low', 'recurring']:
                count = state["priority_summary"].get(priority, 0)
                if count > 0:
                    report.append(f"  {priority.capitalize():12} {count:>5}")
        
        # Queue details
        report.append(f"\nQueue Details:")
        for queue_name, info in state["queues"].items():
            report.append(f"\n  {queue_name}:")
            report.append(f"    Length: {info['length']}")
            report.append(f"    Type: {info.get('type', 'unknown')}")
            
            if info.get('type') == 'priority':
                # Show priority distribution
                if info.get('priority_distribution'):
                    report.append(f"    Priority Distribution:")
                    for priority, count in sorted(info['priority_distribution'].items()):
                        report.append(f"      {priority}: {count}")
                        
                # Show score range
                if info.get('score_range'):
                    report.append(f"    Score Range: {info['score_range']['min']:.1f} - {info['score_range']['max']:.1f}")
                        
                # Show highest priority task
                if info.get('highest_priority_task'):
                    task = info['highest_priority_task']
                    task_type = task.get('type', 'unknown')
                    task_id = task.get('id', 'no-id')[:20]
                    score = task.get('_priority_score', 0)
                    report.append(f"    Highest: {task_type} ({task_id}...) [score: {score:.1f}]")
            else:
                # Show first task for regular queues
                if info.get('first_task'):
                    task = info['first_task']
                    task_type = task.get('type', 'unknown')
                    task_id = task.get('id', 'no-id')[:20]
                    report.append(f"    First: {task_type} ({task_id}...)")
                    
                # Show age of oldest task if in processing queue
                if "processing" in queue_name and info.get('oldest_timestamp'):
                    try:
                        oldest = datetime.fromisoformat(info['oldest_timestamp'])
                        age_minutes = (datetime.now() - oldest).total_seconds() / 60
                        report.append(f"    Oldest Task Age: {age_minutes:.1f} minutes")
                    except:
                        pass
                
        report.append(f"{'='*60}\n")
        
        return '\n'.join(report)
        
    async def get_stuck_tasks(self) -> List[Dict[str, Any]]:
        """Get list of potentially stuck tasks from processing queues"""
        stuck_tasks = []
        
        for queue_name in self.queues:
            if "processing" in queue_name:
                length = await self.redis_client.llen(queue_name)
                if length > 0:
                    # Get all tasks in processing queue
                    items = await self.redis_client.lrange(queue_name, 0, -1)
                    for item in items:
                        task = json.loads(item) if isinstance(item, str) else item
                        if task.get('created_at'):
                            try:
                                created = datetime.fromisoformat(task['created_at'])
                                age_minutes = (datetime.now() - created).total_seconds() / 60
                                if age_minutes > 10:  # Consider stuck if processing > 10 minutes
                                    stuck_tasks.append({
                                        'queue': queue_name,
                                        'task_id': task.get('id'),
                                        'task_type': task.get('type'),
                                        'age_minutes': age_minutes,
                                        'session_id': task.get('session_id')
                                    })
                            except:
                                pass
                                
        return stuck_tasks
        
    def set_alert_threshold(self, alert_type: str, threshold: int):
        """Update alert threshold for a specific type"""
        if alert_type in self.alert_thresholds:
            self.alert_thresholds[alert_type] = threshold
            print(f"[Monitor] Updated {alert_type} threshold to {threshold}")