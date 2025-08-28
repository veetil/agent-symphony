"""Task model for PE-Coder system."""

from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from datetime import datetime
import json
import uuid


@dataclass
class Task:
    """Task model for PE-Coder system."""
    
    # Required fields
    type: str  # CODER_TASK or PE_TASK
    data: Dict[str, Any]
    
    # Auto-generated fields
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    
    # Optional fields
    hook_eligible: bool = False
    priority: int = 0
    session_id: Optional[str] = None
    parent_task_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # Task state fields
    status: str = "PENDING"  # PENDING, IN_PROGRESS, COMPLETED, FAILED
    updated_at: Optional[str] = None
    completed_at: Optional[str] = None
    error: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    
    def to_json(self) -> str:
        """Serialize task to JSON."""
        return json.dumps({
            'id': self.id,
            'type': self.type,
            'data': self.data,
            'hook_eligible': self.hook_eligible,
            'priority': self.priority,
            'session_id': self.session_id,
            'parent_task_id': self.parent_task_id,
            'metadata': self.metadata,
            'created_at': self.created_at,
            'status': self.status,
            'updated_at': self.updated_at,
            'completed_at': self.completed_at,
            'error': self.error,
            'result': self.result
        })
    
    @classmethod
    def from_json(cls, json_str: str) -> 'Task':
        """Deserialize task from JSON."""
        data = json.loads(json_str)
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            type=data['type'],
            data=data['data'],
            hook_eligible=data.get('hook_eligible', False),
            priority=data.get('priority', 0),
            session_id=data.get('session_id'),
            parent_task_id=data.get('parent_task_id'),
            metadata=data.get('metadata', {}),
            created_at=data.get('created_at', datetime.utcnow().isoformat()),
            status=data.get('status', 'PENDING'),
            updated_at=data.get('updated_at'),
            completed_at=data.get('completed_at'),
            error=data.get('error'),
            result=data.get('result')
        )
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Task':
        """Create task from dictionary."""
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            type=data['type'],
            data=data['data'],
            hook_eligible=data.get('hook_eligible', False),
            priority=data.get('priority', 0),
            session_id=data.get('session_id'),
            parent_task_id=data.get('parent_task_id'),
            metadata=data.get('metadata', {}),
            created_at=data.get('created_at', datetime.utcnow().isoformat()),
            status=data.get('status', 'PENDING'),
            updated_at=data.get('updated_at'),
            completed_at=data.get('completed_at'),
            error=data.get('error'),
            result=data.get('result')
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert task to dictionary."""
        return {
            'id': self.id,
            'type': self.type,
            'data': self.data,
            'hook_eligible': self.hook_eligible,
            'priority': self.priority,
            'session_id': self.session_id,
            'parent_task_id': self.parent_task_id,
            'metadata': self.metadata,
            'created_at': self.created_at,
            'status': self.status,
            'updated_at': self.updated_at,
            'completed_at': self.completed_at,
            'error': self.error,
            'result': self.result
        }
    
    def update_status(self, new_status: str) -> None:
        """Update task status with timestamp."""
        self.status = new_status
        self.updated_at = datetime.utcnow().isoformat()
        
        if new_status == "COMPLETED":
            self.completed_at = datetime.utcnow().isoformat()
    
    def set_error(self, error_message: str) -> None:
        """Set error and mark task as failed."""
        self.error = error_message
        self.status = "FAILED"
        self.updated_at = datetime.utcnow().isoformat()
    
    def set_result(self, result: Dict[str, Any]) -> None:
        """Set task result and mark as completed."""
        self.result = result
        self.status = "COMPLETED"
        self.completed_at = datetime.utcnow().isoformat()
        self.updated_at = datetime.utcnow().isoformat()