#!/usr/bin/env python3
"""
Test script for SessionCapture functionality.
Verifies that session IDs are correctly captured from JSONL streams.
"""

import json
import sys
from pathlib import Path

from .session_capture import SessionCapture


def test_session_capture():
    """Test SessionCapture with sample JSONL lines."""
    
    print("Testing SessionCapture functionality...")
    print("-" * 50)
    
    # Create SessionCapture instance
    capture = SessionCapture(agent_type="test")
    
    # Test data - simulating Claude's JSONL output
    test_lines = [
        '{"type": "message", "content": "Starting task..."}',
        '{"type": "session.update", "session": {"id": "session_123_from_update"}}',
        '{"type": "progress", "status": "working"}',
        '{"type": "result", "result": "Task completed", "session_id": "session_456_from_result"}',
        '',  # Empty line
        'Not a JSON line',  # Non-JSON line
        '{"type": "message", "content": "Another message"}',
        '{"type": "result", "result": "Final result", "session_id": "session_789_final"}',
    ]
    
    print("Processing test JSONL lines:")
    for i, line in enumerate(test_lines, 1):
        print(f"\nLine {i}: {line[:50]}..." if len(line) > 50 else f"\nLine {i}: {line}")
        capture.process_line(line)
        
        if capture.has_session():
            print(f"  ✓ Session captured: {capture.get_session_id()}")
        else:
            print(f"  - No session captured yet")
    
    print("\n" + "-" * 50)
    print("Final SessionCapture state:")
    print(f"  {capture}")
    print(f"  Has session: {capture.has_session()}")
    print(f"  Session ID: {capture.get_session_id()}")
    print(f"  Capture time: {capture.get_capture_time()}")
    
    # Test reset functionality
    print("\nTesting reset functionality...")
    capture.reset()
    print(f"  After reset: {capture}")
    print(f"  Has session: {capture.has_session()}")
    
    return capture.get_session_id() is None  # Should be None after reset


def test_with_real_claude_output():
    """Test with more realistic Claude output."""
    
    print("\n" + "=" * 50)
    print("Testing with realistic Claude JSONL output...")
    print("-" * 50)
    
    capture = SessionCapture(agent_type="pe")
    
    # Realistic Claude JSONL output
    realistic_lines = [
        '{"type":"session.start","timestamp":"2024-01-20T10:00:00Z"}',
        '{"type":"message","role":"assistant","content":"I understand the task."}',
        '{"type":"session.update","session":{"id":"01JFKXYZ123456789ABCDEF","status":"active"}}',
        '{"type":"tool.use","tool":"read_file","params":{"path":"test.py"}}',
        '{"type":"result","result":"{\\"feedback_type\\":\\"continue\\",\\"message\\":\\"Code looks good\\"}","session_id":"01JFKXYZ123456789ABCDEF","timestamp":"2024-01-20T10:00:05Z"}',
    ]
    
    for line in realistic_lines:
        capture.process_line(line)
    
    print(f"Final session ID: {capture.get_session_id()}")
    assert capture.get_session_id() == "01JFKXYZ123456789ABCDEF", "Session ID not captured correctly"
    print("✓ Realistic Claude output test passed!")
    
    return True


def test_integration_with_claude_executor():
    """Test integration with ClaudeExecutor."""
    
    print("\n" + "=" * 50)
    print("Testing integration with ClaudeExecutor...")
    print("-" * 50)
    
    from claude_utils import ClaudeExecutor
    
    executor = ClaudeExecutor()
    
    # Test extract_session_id method (existing functionality)
    test_jsonl = """
{"type":"message","content":"Processing..."}
{"type":"result","result":"Done","session_id":"test_session_123"}
{"type":"session.update","session":{"id":"test_session_456"}}
    """.strip()
    
    session_id = executor.extract_session_id(test_jsonl)
    print(f"Extracted session ID: {session_id}")
    assert session_id == "test_session_123", "Session extraction failed"
    print("✓ ClaudeExecutor integration test passed!")
    
    return True


if __name__ == "__main__":
    print("=" * 50)
    print("SessionCapture Test Suite")
    print("=" * 50)
    
    try:
        # Run tests
        test1_passed = test_session_capture()
        test2_passed = test_with_real_claude_output()
        test3_passed = test_integration_with_claude_executor()
        
        print("\n" + "=" * 50)
        print("Test Results:")
        print(f"  Basic functionality: {'✓ PASSED' if test1_passed else '✗ FAILED'}")
        print(f"  Realistic output: {'✓ PASSED' if test2_passed else '✗ FAILED'}")
        print(f"  Integration: {'✓ PASSED' if test3_passed else '✗ FAILED'}")
        print("=" * 50)
        
        if all([test1_passed, test2_passed, test3_passed]):
            print("\n✓ All tests passed successfully!")
            sys.exit(0)
        else:
            print("\n✗ Some tests failed!")
            sys.exit(1)
            
    except Exception as e:
        print(f"\n✗ Test suite failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)