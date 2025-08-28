"""
Flow tracker for distributed work tracking through the system.
Tracks how tasks flow through different agents and queues with priority information.
"""

import uuid
from typing import Dict, Any, Optional, List
from datetime import datetime
from pathlib import Path
import json
from enum import Enum


class FlowStatus(Enum):
    """Flow status enumeration"""
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"


class FlowEvent(Enum):
    """Standard flow events"""
    FLOW_STARTED = "flow_started"
    FLOW_ENDED = "flow_ended"
    TASK_QUEUED = "task_queued"
    TASK_DEQUEUED = "task_dequeued"
    TASK_PROCESSING = "task_processing"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    PRIORITY_CHANGED = "priority_changed"
    TASK_MERGED = "task_merged"
    TASK_SUPERSEDED = "task_superseded"
    AGENT_STARTED = "agent_started"
    AGENT_STOPPED = "agent_stopped"
    TIMER_TRIGGERED = "timer_triggered"
    FEEDBACK_REQUESTED = "feedback_requested"
    FEEDBACK_RECEIVED = "feedback_received"


class FlowTracker:
    """Track the flow of work through the distributed system"""
    
    def __init__(self, trace_dir: str = "./traces"):
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.active_flows = {}
        self.flow_index = {}  # Map task_id to flow_id for quick lookup
        
    def start_flow(self, flow_type: str, initial_data: Dict[str, Any] = None) -> str:
        """Start tracking a new flow"""
        flow_id = str(uuid.uuid4())[:8]
        
        flow = {
            "flow_id": flow_id,
            "type": flow_type,
            "started_at": datetime.now().isoformat(),
            "initial_data": initial_data or {},
            "events": [],
            "status": FlowStatus.ACTIVE.value,
            "priority_info": {
                "initial_priority": initial_data.get("priority") if initial_data else None,
                "current_priority": initial_data.get("priority") if initial_data else None,
                "priority_changes": []
            },
            "agents_involved": set(),
            "queues_visited": []
        }
        
        # Track task_id if provided
        if initial_data and initial_data.get("task_id"):
            self.flow_index[initial_data["task_id"]] = flow_id
        
        self.active_flows[flow_id] = flow
        self._save_event(flow_id, FlowEvent.FLOW_STARTED.value, {"type": flow_type})
        
        print(f"[FlowTracker] Started flow {flow_id} ({flow_type})")
        return flow_id
        
    def add_event(self, flow_id: str, event_type: str, data: Dict[str, Any] = None):
        """Add an event to a flow"""
        # Try to find flow by task_id if flow_id not found
        if flow_id not in self.active_flows and data and data.get("task_id"):
            flow_id = self.flow_index.get(data["task_id"])
            
        if flow_id not in self.active_flows:
            print(f"[FlowTracker] Unknown flow: {flow_id}")
            return
            
        event = {
            "timestamp": datetime.now().isoformat(),
            "type": event_type,
            "data": data or {}
        }
        
        flow = self.active_flows[flow_id]
        flow["events"].append(event)
        
        # Track agent involvement
        if data and data.get("agent"):
            if isinstance(flow["agents_involved"], set):
                flow["agents_involved"].add(data["agent"])
            else:
                flow["agents_involved"] = {data["agent"]}
                
        # Track queue visits
        if data and data.get("queue"):
            flow["queues_visited"].append({
                "queue": data["queue"],
                "timestamp": datetime.now().isoformat(),
                "event": event_type
            })
            
        # Track priority changes
        if event_type == FlowEvent.PRIORITY_CHANGED.value and data:
            flow["priority_info"]["priority_changes"].append({
                "timestamp": datetime.now().isoformat(),
                "old_priority": data.get("old_priority"),
                "new_priority": data.get("new_priority"),
                "reason": data.get("reason")
            })
            flow["priority_info"]["current_priority"] = data.get("new_priority")
        
        self._save_event(flow_id, event_type, data)
        
    def end_flow(self, flow_id: str, status: str = "completed", result: Any = None):
        """End tracking a flow"""
        # Try to find flow by task_id if flow_id not found
        if flow_id not in self.active_flows and result and isinstance(result, dict) and result.get("task_id"):
            flow_id = self.flow_index.get(result["task_id"])
            
        if flow_id not in self.active_flows:
            return
            
        flow = self.active_flows[flow_id]
        flow["ended_at"] = datetime.now().isoformat()
        flow["status"] = status
        flow["result"] = result
        
        # Convert set to list for JSON serialization
        if isinstance(flow["agents_involved"], set):
            flow["agents_involved"] = list(flow["agents_involved"])
        
        # Calculate duration
        start = datetime.fromisoformat(flow["started_at"])
        end = datetime.fromisoformat(flow["ended_at"])
        flow["duration_seconds"] = (end - start).total_seconds()
        
        # Calculate time spent in each queue
        if flow["queues_visited"]:
            queue_times = {}
            for i, visit in enumerate(flow["queues_visited"]):
                queue = visit["queue"]
                if queue not in queue_times:
                    queue_times[queue] = 0
                    
                # Calculate time until next event or end
                visit_time = datetime.fromisoformat(visit["timestamp"])
                if i < len(flow["queues_visited"]) - 1:
                    next_time = datetime.fromisoformat(flow["queues_visited"][i + 1]["timestamp"])
                else:
                    next_time = end
                    
                queue_times[queue] += (next_time - visit_time).total_seconds()
                
            flow["queue_times"] = queue_times
        
        self._save_event(flow_id, FlowEvent.FLOW_ENDED.value, {"status": status, "result": result})
        self._save_flow_trace(flow)
        
        # Clean up index
        if flow.get("initial_data", {}).get("task_id"):
            task_id = flow["initial_data"]["task_id"]
            if task_id in self.flow_index:
                del self.flow_index[task_id]
        
        del self.active_flows[flow_id]
        print(f"[FlowTracker] Ended flow {flow_id} ({status})")
        
    def track_task_flow(self, task: Dict[str, Any], event: str, **kwargs):
        """Convenience method to track task-related flow events"""
        task_id = task.get("id")
        
        # Check if we're already tracking this task
        flow_id = self.flow_index.get(task_id)
        
        if not flow_id and event == FlowEvent.TASK_QUEUED.value:
            # Start a new flow for this task
            flow_id = self.start_flow("task_processing", {
                "task_id": task_id,
                "task_type": task.get("type"),
                "session_id": task.get("session_id"),
                "priority": task.get("priority"),
                "priority_score": task.get("priority_score")
            })
        
        if flow_id:
            event_data = {
                "task_id": task_id,
                "task_type": task.get("type"),
                **kwargs
            }
            self.add_event(flow_id, event, event_data)
            
    def track_priority_flow(self, task_id: str, old_priority: float, new_priority: float, reason: str = None):
        """Track priority changes in task flow"""
        flow_id = self.flow_index.get(task_id)
        if flow_id:
            self.add_event(flow_id, FlowEvent.PRIORITY_CHANGED.value, {
                "task_id": task_id,
                "old_priority": old_priority,
                "new_priority": new_priority,
                "reason": reason
            })
            
    def _save_event(self, flow_id: str, event_type: str, data: Dict[str, Any] = None):
        """Save event to trace file"""
        trace_file = self.trace_dir / f"flow_{flow_id}.jsonl"
        
        event_record = {
            "flow_id": flow_id,
            "timestamp": datetime.now().isoformat(),
            "event": event_type,
            "data": data or {}
        }
        
        with open(trace_file, 'a') as f:
            f.write(json.dumps(event_record) + '\n')
            
    def _save_flow_trace(self, flow: Dict[str, Any]):
        """Save complete flow trace"""
        summary_file = self.trace_dir / f"flow_{flow['flow_id']}_summary.json"
        
        with open(summary_file, 'w') as f:
            json.dump(flow, f, indent=2, default=str)
            
    def get_flow_summary(self, flow_id: str) -> Optional[str]:
        """Get a summary of a flow"""
        flow = self.active_flows.get(flow_id)
        if not flow:
            # Try to load from file
            summary_file = self.trace_dir / f"flow_{flow_id}_summary.json"
            if summary_file.exists():
                with open(summary_file, 'r') as f:
                    flow = json.load(f)
            else:
                return None
                
        summary = []
        summary.append(f"\nFlow {flow_id} ({flow['type']})")
        summary.append(f"Started: {flow['started_at']}")
        
        if 'ended_at' in flow:
            summary.append(f"Ended: {flow['ended_at']}")
            summary.append(f"Duration: {flow.get('duration_seconds', 0):.2f}s")
            summary.append(f"Status: {flow['status']}")
            
        # Priority information
        if flow.get('priority_info'):
            priority_info = flow['priority_info']
            summary.append(f"Priority: {priority_info.get('current_priority', 'N/A')}")
            if priority_info.get('priority_changes'):
                summary.append(f"Priority Changes: {len(priority_info['priority_changes'])}")
                
        # Agents and queues
        agents = flow.get('agents_involved', [])
        if agents:
            if isinstance(agents, set):
                agents = list(agents)
            summary.append(f"Agents Involved: {', '.join(agents)}")
            
        queues = flow.get('queues_visited', [])
        if queues:
            unique_queues = list(set(q['queue'] for q in queues))
            summary.append(f"Queues Visited: {', '.join(unique_queues)}")
            
        # Queue times
        if flow.get('queue_times'):
            summary.append("Queue Times:")
            for queue, time_spent in flow['queue_times'].items():
                summary.append(f"  - {queue}: {time_spent:.2f}s")
            
        summary.append(f"Events: {len(flow.get('events', []))}")
        
        # Show last 5 events
        if flow.get('events'):
            summary.append("\nRecent events:")
            for event in flow['events'][-5:]:
                summary.append(f"  - {event['type']} at {event['timestamp']}")
                
        return '\n'.join(summary)
        
    def get_active_flows(self) -> List[Dict[str, Any]]:
        """Get list of currently active flows"""
        active = []
        for flow_id, flow in self.active_flows.items():
            active.append({
                'flow_id': flow_id,
                'type': flow['type'],
                'started_at': flow['started_at'],
                'events_count': len(flow.get('events', [])),
                'current_priority': flow.get('priority_info', {}).get('current_priority'),
                'agents_involved': list(flow.get('agents_involved', [])) if isinstance(flow.get('agents_involved'), set) else flow.get('agents_involved', [])
            })
        return active
        
    def analyze_flow_patterns(self) -> Dict[str, Any]:
        """Analyze patterns in completed flows"""
        analysis = {
            'total_flows': 0,
            'avg_duration': 0,
            'flow_types': {},
            'status_distribution': {},
            'priority_patterns': {
                'flows_with_priority_changes': 0,
                'avg_priority_changes': 0
            },
            'queue_patterns': {},
            'agent_patterns': {}
        }
        
        # Load all completed flow summaries
        completed_flows = []
        for summary_file in self.trace_dir.glob("flow_*_summary.json"):
            with open(summary_file, 'r') as f:
                completed_flows.append(json.load(f))
                
        if not completed_flows:
            return analysis
            
        analysis['total_flows'] = len(completed_flows)
        
        total_duration = 0
        total_priority_changes = 0
        
        for flow in completed_flows:
            # Duration
            if 'duration_seconds' in flow:
                total_duration += flow['duration_seconds']
                
            # Flow types
            flow_type = flow.get('type', 'unknown')
            analysis['flow_types'][flow_type] = analysis['flow_types'].get(flow_type, 0) + 1
            
            # Status distribution
            status = flow.get('status', 'unknown')
            analysis['status_distribution'][status] = analysis['status_distribution'].get(status, 0) + 1
            
            # Priority patterns
            if flow.get('priority_info', {}).get('priority_changes'):
                analysis['priority_patterns']['flows_with_priority_changes'] += 1
                total_priority_changes += len(flow['priority_info']['priority_changes'])
                
            # Queue patterns
            if flow.get('queue_times'):
                for queue, time_spent in flow['queue_times'].items():
                    if queue not in analysis['queue_patterns']:
                        analysis['queue_patterns'][queue] = {
                            'total_time': 0,
                            'visit_count': 0
                        }
                    analysis['queue_patterns'][queue]['total_time'] += time_spent
                    analysis['queue_patterns'][queue]['visit_count'] += 1
                    
            # Agent patterns
            agents = flow.get('agents_involved', [])
            for agent in agents:
                analysis['agent_patterns'][agent] = analysis['agent_patterns'].get(agent, 0) + 1
                
        # Calculate averages
        if analysis['total_flows'] > 0:
            analysis['avg_duration'] = total_duration / analysis['total_flows']
            
            if analysis['priority_patterns']['flows_with_priority_changes'] > 0:
                analysis['priority_patterns']['avg_priority_changes'] = \
                    total_priority_changes / analysis['priority_patterns']['flows_with_priority_changes']
                    
        # Calculate average queue times
        for queue_data in analysis['queue_patterns'].values():
            if queue_data['visit_count'] > 0:
                queue_data['avg_time'] = queue_data['total_time'] / queue_data['visit_count']
                
        return analysis
        
    def visualize_flow(self, flow_id: str) -> str:
        """Generate a text-based visualization of a flow"""
        flow = self.active_flows.get(flow_id)
        if not flow:
            # Try to load from file
            summary_file = self.trace_dir / f"flow_{flow_id}_summary.json"
            if summary_file.exists():
                with open(summary_file, 'r') as f:
                    flow = json.load(f)
            else:
                return "Flow not found"
                
        viz = []
        viz.append(f"\n{'='*60}")
        viz.append(f"Flow Visualization: {flow_id}")
        viz.append(f"{'='*60}")
        viz.append(f"Type: {flow['type']}")
        viz.append(f"Status: {flow.get('status', 'active')}")
        
        if flow.get('priority_info'):
            viz.append(f"Priority: {flow['priority_info'].get('initial_priority')} → {flow['priority_info'].get('current_priority')}")
            
        viz.append(f"\nTimeline:")
        viz.append("-" * 40)
        
        # Show events in chronological order
        for event in flow.get('events', []):
            timestamp = event['timestamp'].split('T')[1].split('.')[0]  # Extract time
            event_type = event['type']
            data = event.get('data', {})
            
            # Format event based on type
            if event_type == FlowEvent.TASK_QUEUED.value:
                viz.append(f"  {timestamp} → Queued in {data.get('queue', 'unknown')}")
            elif event_type == FlowEvent.TASK_PROCESSING.value:
                viz.append(f"  {timestamp} ⚙ Processing by {data.get('agent', 'unknown')}")
            elif event_type == FlowEvent.TASK_COMPLETED.value:
                viz.append(f"  {timestamp} ✓ Completed")
            elif event_type == FlowEvent.TASK_FAILED.value:
                viz.append(f"  {timestamp} ✗ Failed: {data.get('error', 'unknown error')}")
            elif event_type == FlowEvent.PRIORITY_CHANGED.value:
                viz.append(f"  {timestamp} ↑ Priority: {data.get('old_priority')} → {data.get('new_priority')}")
            else:
                viz.append(f"  {timestamp} • {event_type}")
                
        viz.append(f"{'='*60}")
        
        return '\n'.join(viz)