#!/usr/bin/env python3
"""
SessionCapture - Minimal session capture from JSONL stream.
Extracts session IDs from Claude's JSONL output without modifying agent logic.
Part of Step 1 of the minimal polling implementation.
"""

import json
import logging
from typing import Optional
from datetime import datetime


class SessionCapture:
    """
    Minimal session capture from JSONL stream.
    
    This class monitors Claude's JSONL output stream and extracts session IDs
    without modifying any existing agent logic. It's designed to be a 
    non-intrusive addition that enables session resumption for polling.
    """
    
    def __init__(self, agent_type: str = "unknown"):
        """
        Initialize session capture.
        
        Args:
            agent_type: Type of agent (pe, coder, etc.) for logging
        """
        self.agent_type = agent_type
        self.session_id: Optional[str] = None
        self.last_captured: Optional[datetime] = None
        self.logger = logging.getLogger(f"SessionCapture.{agent_type}")
        
        # Setup logging if not already configured
        if not self.logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                f'%(asctime)s - [{agent_type.upper()}] SessionCapture - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.DEBUG)
    
    def process_line(self, line: str) -> None:
        """
        Extract session_id from JSONL line if present.
        
        Claude provides session_id in various message types:
        - type: "result" messages contain session_id
        - type: "session.update" messages contain session.id
        
        Args:
            line: A single line from Claude's JSONL output stream
        """
        try:
            if not line.strip():
                return
                
            data = json.loads(line)
            
            # Check for session_id in result messages
            if 'session_id' in data:
                self.session_id = data['session_id']
                self.last_captured = datetime.now()
                self.logger.debug(f"Captured session_id from result: {self.session_id}")
                
            # Also check for session.update messages (alternative format)
            elif data.get('type') == 'session.update' and 'session' in data:
                session_info = data.get('session', {})
                if 'id' in session_info:
                    self.session_id = session_info['id']
                    self.last_captured = datetime.now()
                    self.logger.debug(f"Captured session_id from session.update: {self.session_id}")
                    
        except json.JSONDecodeError:
            # Ignore non-JSON lines (could be plain text output)
            pass
        except Exception as e:
            # Log but don't fail - session capture should not break the flow
            self.logger.debug(f"Session capture error (non-critical): {e}")
    
    def get_session_id(self) -> Optional[str]:
        """
        Get the last captured session ID.
        
        Returns:
            The most recently captured session ID, or None if no session captured
        """
        return self.session_id
    
    def get_capture_time(self) -> Optional[datetime]:
        """
        Get the timestamp of the last session capture.
        
        Returns:
            Datetime of last capture, or None if no session captured
        """
        return self.last_captured
    
    def has_session(self) -> bool:
        """
        Check if a session ID has been captured.
        
        Returns:
            True if a session ID is available, False otherwise
        """
        return self.session_id is not None
    
    def reset(self) -> None:
        """
        Reset the captured session information.
        Useful when starting a new agent execution.
        """
        self.session_id = None
        self.last_captured = None
        self.logger.debug("Session capture reset")
    
    def __str__(self) -> str:
        """String representation of the current session state."""
        if self.has_session():
            return f"SessionCapture({self.agent_type}): {self.session_id} @ {self.last_captured}"
        return f"SessionCapture({self.agent_type}): No session captured"
    
    def __repr__(self) -> str:
        """Developer-friendly representation."""
        return (f"SessionCapture(agent_type='{self.agent_type}', "
                f"session_id={self.session_id!r}, "
                f"last_captured={self.last_captured!r})")