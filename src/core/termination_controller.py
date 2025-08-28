#!/usr/bin/env python3
"""
Termination Controller Module - Workflow termination logic

This module provides termination control for the PE-Coder workflow with:
- Simple AND logic: CODER_TASK_COMPLETE AND PE_TERMINATION_SIGNAL
- Global state monitoring via Redis
- Workflow termination flag management
- Clear termination decision logging
- Redis Pub/Sub support for real-time termination signaling
"""

import json
import logging
import asyncio
from typing import Dict, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime


@dataclass
class TerminationState:
    """State of termination conditions."""
    coder_task_complete: bool = False
    pe_termination_signal: bool = False
    pe_feedback_type: str = ""
    workflow_terminated: bool = False
    termination_reason: str = ""
    timestamp: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "coder_task_complete": self.coder_task_complete,
            "pe_termination_signal": self.pe_termination_signal,
            "pe_feedback_type": self.pe_feedback_type,
            "workflow_terminated": self.workflow_terminated,
            "termination_reason": self.termination_reason,
            "timestamp": self.timestamp
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TerminationState':
        """Create from dictionary."""
        return cls(
            coder_task_complete=data.get("coder_task_complete", False),
            pe_termination_signal=data.get("pe_termination_signal", False),
            pe_feedback_type=data.get("pe_feedback_type", ""),
            workflow_terminated=data.get("workflow_terminated", False),
            termination_reason=data.get("termination_reason", ""),
            timestamp=data.get("timestamp", "")
        )


class TerminationController:
    """
    Termination Controller for PE-Coder workflow.
    
    Features:
    - Simple AND logic for termination decision
    - Global state monitoring via Redis
    - Workflow termination flag management
    - Detailed termination logging
    - Redis Pub/Sub for real-time termination broadcasting
    """
    
    # Redis keys for global state
    REDIS_KEYS = {
        "CODER_TASK_COMPLETE": "CODER_TASK_COMPLETE",
        "PE_TERMINATION_SIGNAL": "PE_TERMINATION_SIGNAL",
        "PE_FEEDBACK_TYPE": "PE_FEEDBACK_TYPE",
        "WORKFLOW_TERMINATED": "WORKFLOW_TERMINATED",
        "TERMINATION_REASON": "TERMINATION_REASON",
        "TERMINATION_TIMESTAMP": "TERMINATION_TIMESTAMP"
    }
    
    def __init__(self, redis_client=None, logger: Optional[logging.Logger] = None):
        """
        Initialize Termination Controller.
        
        Args:
            redis_client: Redis client for state management
            logger: Optional logger instance
        """
        self.redis_client = redis_client
        self.logger = logger or logging.getLogger(__name__)
        self.current_state = TerminationState()
        self.pubsub = None
        self.termination_channel = "termination:channel"
        
        # Track previous state to reduce log verbosity
        self.previous_state = TerminationState()
        self.last_log_time = None
        
        # Setup pub/sub if Redis is available
        if self.redis_client:
            self.setup_pubsub()
    
    def update_coder_state(self, task_complete: bool, response: Optional[Dict[str, Any]] = None):
        """
        Update Coder agent state.
        
        Args:
            task_complete: Whether Coder marked task as complete
            response: Optional full Coder response for context
        """
        self.current_state.coder_task_complete = task_complete
        
        if self.redis_client:
            self.redis_client.set(
                self.REDIS_KEYS["CODER_TASK_COMPLETE"], 
                "true" if task_complete else "false"
            )
        
        self.logger.info(f"Updated Coder state: task_complete={task_complete}")
        
        if response:
            self.logger.debug(f"Coder response context: {response}")
    
    def update_pe_state(
        self, 
        termination_signal: bool, 
        feedback_type: str = "",
        response: Optional[Dict[str, Any]] = None
    ):
        """
        Update PE agent state.
        
        Args:
            termination_signal: Whether PE sent termination signal
            feedback_type: Type of feedback from PE
            response: Optional full PE response for context
        """
        self.current_state.pe_termination_signal = termination_signal
        self.current_state.pe_feedback_type = feedback_type
        
        if self.redis_client:
            self.redis_client.set(
                self.REDIS_KEYS["PE_TERMINATION_SIGNAL"],
                "true" if termination_signal else "false"
            )
            self.redis_client.set(
                self.REDIS_KEYS["PE_FEEDBACK_TYPE"],
                feedback_type
            )
        
        self.logger.info(
            f"Updated PE state: termination_signal={termination_signal}, "
            f"feedback_type={feedback_type}"
        )
        
        if response:
            self.logger.debug(f"PE response context: {response}")
    
    def check_termination(self) -> Tuple[bool, str]:
        """
        Check if workflow should terminate.
        
        Uses simple AND logic:
        - CODER_TASK_COMPLETE must be True
        - PE_TERMINATION_SIGNAL must be True
        
        Returns:
            (should_terminate, reason)
        """
        # Check if state has changed since last check
        state_changed = (
            self.current_state.coder_task_complete != self.previous_state.coder_task_complete or
            self.current_state.pe_termination_signal != self.previous_state.pe_termination_signal or
            self.current_state.pe_feedback_type != self.previous_state.pe_feedback_type
        )
        
        # Simple AND logic
        should_terminate = (
            self.current_state.coder_task_complete and
            self.current_state.pe_termination_signal
        )
        
        # Determine reason
        if should_terminate:
            if self.current_state.pe_feedback_type == "approved":
                reason = "Work approved by PE agent"
            elif self.current_state.pe_feedback_type == "complete":
                reason = "Work completed successfully"
            elif self.current_state.pe_feedback_type == "error":
                reason = "Terminated due to error"
            else:
                reason = "Both termination conditions met"
        else:
            missing = []
            if not self.current_state.coder_task_complete:
                missing.append("Coder task not complete")
            if not self.current_state.pe_termination_signal:
                missing.append("PE termination signal not received")
            reason = f"Conditions not met: {', '.join(missing)}"
        
        # Only log if state has changed or this is a termination
        if state_changed or should_terminate:
            self.logger.info("="*60)
            self.logger.info("TERMINATION CONDITIONS CHANGED")
            self.logger.info("="*60)
            
            # Log what changed
            if self.current_state.coder_task_complete != self.previous_state.coder_task_complete:
                self.logger.info(f"✓ Coder task_complete: {self.previous_state.coder_task_complete} → {self.current_state.coder_task_complete}")
            if self.current_state.pe_termination_signal != self.previous_state.pe_termination_signal:
                self.logger.info(f"✓ PE termination_signal: {self.previous_state.pe_termination_signal} → {self.current_state.pe_termination_signal}")
            if self.current_state.pe_feedback_type != self.previous_state.pe_feedback_type:
                self.logger.info(f"✓ PE feedback_type: '{self.previous_state.pe_feedback_type}' → '{self.current_state.pe_feedback_type}'")
            
            self.logger.info("="*40)
            self.logger.info(f"TERMINATION DECISION: {'YES' if should_terminate else 'NO'}")
            self.logger.info(f"REASON: {reason}")
            self.logger.info("="*40)
            
            # Update previous state for next comparison
            self.previous_state = TerminationState(
                coder_task_complete=self.current_state.coder_task_complete,
                pe_termination_signal=self.current_state.pe_termination_signal,
                pe_feedback_type=self.current_state.pe_feedback_type,
                workflow_terminated=self.current_state.workflow_terminated,
                termination_reason=self.current_state.termination_reason,
                timestamp=self.current_state.timestamp
            )
        else:
            # Log a single line summary for unchanged state
            self.logger.debug(f"Termination check: Coder={self.current_state.coder_task_complete}, PE={self.current_state.pe_termination_signal} - No change")
        
        # Update workflow terminated flag if terminating
        if should_terminate:
            self.set_workflow_terminated(reason)
        
        return should_terminate, reason
    
    def set_workflow_terminated(self, reason: str = ""):
        """
        Set workflow as terminated.
        
        Args:
            reason: Reason for termination
        """
        self.current_state.workflow_terminated = True
        self.current_state.termination_reason = reason
        self.current_state.timestamp = datetime.now().isoformat()
        
        if self.redis_client:
            self.redis_client.set(self.REDIS_KEYS["WORKFLOW_TERMINATED"], "true")
            self.redis_client.set(self.REDIS_KEYS["TERMINATION_REASON"], reason)
            self.redis_client.set(
                self.REDIS_KEYS["TERMINATION_TIMESTAMP"], 
                self.current_state.timestamp
            )
        
        self.logger.info(f"✅ WORKFLOW TERMINATED: {reason}")
    
    def reset_state(self):
        """Reset all termination state."""
        self.current_state = TerminationState()
        
        if self.redis_client:
            for key in self.REDIS_KEYS.values():
                self.redis_client.delete(key)
        
        self.logger.info("Termination state reset")
    
    def get_state(self) -> TerminationState:
        """
        Get current termination state.
        
        Returns:
            Current TerminationState
        """
        # If Redis available, sync from Redis
        if self.redis_client:
            self.sync_from_redis()
        
        return self.current_state
    
    def sync_from_redis(self):
        """Sync state from Redis."""
        if not self.redis_client:
            return
        
        # Read Coder state
        coder_complete = self.redis_client.get(self.REDIS_KEYS["CODER_TASK_COMPLETE"])
        if coder_complete:
            self.current_state.coder_task_complete = (coder_complete.lower() == "true")
        
        # Read PE state
        pe_signal = self.redis_client.get(self.REDIS_KEYS["PE_TERMINATION_SIGNAL"])
        if pe_signal:
            self.current_state.pe_termination_signal = (pe_signal.lower() == "true")
        
        pe_feedback = self.redis_client.get(self.REDIS_KEYS["PE_FEEDBACK_TYPE"])
        if pe_feedback:
            self.current_state.pe_feedback_type = pe_feedback
        
        # Read workflow state
        workflow_terminated = self.redis_client.get(self.REDIS_KEYS["WORKFLOW_TERMINATED"])
        if workflow_terminated:
            self.current_state.workflow_terminated = (workflow_terminated.lower() == "true")
        
        termination_reason = self.redis_client.get(self.REDIS_KEYS["TERMINATION_REASON"])
        if termination_reason:
            self.current_state.termination_reason = termination_reason
        
        termination_timestamp = self.redis_client.get(self.REDIS_KEYS["TERMINATION_TIMESTAMP"])
        if termination_timestamp:
            self.current_state.timestamp = termination_timestamp
    
    def monitor_state(self, interval: int = 1) -> bool:
        """
        Monitor state and check for termination.
        
        Args:
            interval: Check interval in seconds
        
        Returns:
            True if workflow should terminate
        """
        import time
        
        self.logger.info("Starting termination monitoring...")
        
        while True:
            # Sync from Redis
            self.sync_from_redis()
            
            # Check termination
            should_terminate, reason = self.check_termination()
            
            if should_terminate:
                return True
            
            # Wait before next check
            time.sleep(interval)
    
    def get_termination_summary(self) -> Dict[str, Any]:
        """
        Get summary of termination state.
        
        Returns:
            Dictionary with termination summary
        """
        state = self.get_state()
        
        return {
            "conditions": {
                "coder_task_complete": state.coder_task_complete,
                "pe_termination_signal": state.pe_termination_signal
            },
            "workflow_terminated": state.workflow_terminated,
            "termination_reason": state.termination_reason,
            "pe_feedback_type": state.pe_feedback_type,
            "timestamp": state.timestamp,
            "can_terminate": state.coder_task_complete and state.pe_termination_signal
        }
    
    def setup_pubsub(self):
        """Setup Redis pub/sub for termination signals."""
        if not self.redis_client:
            return
        
        try:
            # Create pubsub instance
            self.pubsub = self.redis_client.pubsub()
            self.pubsub.subscribe(self.termination_channel)
            self.logger.info(f"Subscribed to termination channel: {self.termination_channel}")
        except Exception as e:
            self.logger.error(f"Failed to setup pub/sub: {e}")
            self.pubsub = None
    
    def broadcast_termination(self, reason: str = "", exit_code: int = 0):
        """
        Broadcast termination signal to all components via Redis pub/sub.
        
        Args:
            reason: Reason for termination
            exit_code: Exit code (0 for success, non-zero for error)
        """
        if not self.redis_client:
            self.logger.warning("Cannot broadcast termination - Redis not available")
            return
        
        # Create termination message
        termination_msg = {
            "action": "terminate",
            "reason": reason or self.current_state.termination_reason,
            "exit_code": exit_code,
            "timestamp": datetime.now().isoformat(),
            "pe_feedback_type": self.current_state.pe_feedback_type,
            "coder_complete": self.current_state.coder_task_complete,
            "pe_signal": self.current_state.pe_termination_signal
        }
        
        try:
            # Publish to termination channel
            self.redis_client.publish(
                self.termination_channel,
                json.dumps(termination_msg)
            )
            self.logger.info(f"✅ Broadcasted termination signal: {reason}")
            self.logger.debug(f"Termination message: {termination_msg}")
        except Exception as e:
            self.logger.error(f"Failed to broadcast termination: {e}")
    
    async def wait_for_termination_signal(self) -> Dict[str, Any]:
        """
        Wait for termination signal via Redis pub/sub.
        
        Returns:
            Termination message data
        """
        if not self.pubsub:
            self.logger.warning("Pub/sub not available, falling back to polling")
            return await self.poll_for_termination()
        
        self.logger.info("Waiting for termination signal via pub/sub...")
        
        try:
            # Listen for messages
            for message in self.pubsub.listen():
                if message['type'] == 'message':
                    data = json.loads(message['data'])
                    if data.get('action') == 'terminate':
                        self.logger.info(f"Received termination signal: {data.get('reason')}")
                        return data
                    
        except Exception as e:
            self.logger.error(f"Error waiting for termination signal: {e}")
            return {}
    
    async def poll_for_termination(self, interval: float = 1.0) -> Dict[str, Any]:
        """
        Poll for termination flag in Redis (fallback method).
        
        Args:
            interval: Polling interval in seconds
            
        Returns:
            Termination data
        """
        self.logger.info("Polling for termination flag...")
        
        while True:
            # Sync from Redis
            self.sync_from_redis()
            
            # Check if workflow terminated
            if self.current_state.workflow_terminated:
                return {
                    "action": "terminate",
                    "reason": self.current_state.termination_reason,
                    "timestamp": self.current_state.timestamp
                }
            
            # Wait before next check
            await asyncio.sleep(interval)
    
    def handle_pe_approval(self, pe_response: Dict[str, Any]):
        """
        Handle PE approval feedback and trigger termination if appropriate.
        
        Args:
            pe_response: PE agent response containing feedback
        """
        feedback_type = pe_response.get("feedback_type", "")
        
        if feedback_type == "approved":
            self.logger.info("🎉 PE APPROVAL RECEIVED - Initiating termination")
            
            # Update PE state
            self.update_pe_state(
                termination_signal=True,
                feedback_type="approved",
                response=pe_response
            )
            
            # Check if Coder also complete
            if self.current_state.coder_task_complete:
                # Both conditions met - trigger termination
                should_terminate, reason = self.check_termination()
                
                if should_terminate:
                    # Broadcast termination to all components
                    self.broadcast_termination(reason, exit_code=0)
            else:
                self.logger.info("Waiting for Coder task completion before termination")


# Example usage function for testing
def example_usage():
    """Example of how to use TerminationController."""
    import logging
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Create controller (without Redis for this example)
    controller = TerminationController()
    
    print("Testing Termination Controller")
    print("="*60)
    
    # Test 1: Neither condition met
    print("\nTest 1: No conditions met")
    should_terminate, reason = controller.check_termination()
    print(f"Result: {should_terminate}, Reason: {reason}")
    
    # Test 2: Only Coder complete
    print("\nTest 2: Only Coder task complete")
    controller.update_coder_state(task_complete=True)
    should_terminate, reason = controller.check_termination()
    print(f"Result: {should_terminate}, Reason: {reason}")
    
    # Test 3: Both conditions met
    print("\nTest 3: Both conditions met")
    controller.update_pe_state(termination_signal=True, feedback_type="complete")
    should_terminate, reason = controller.check_termination()
    print(f"Result: {should_terminate}, Reason: {reason}")
    
    # Get summary
    print("\nFinal Summary:")
    summary = controller.get_termination_summary()
    for key, value in summary.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    example_usage()