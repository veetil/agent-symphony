"""
Async operation debugger for tracing and performance monitoring.
Provides decorators and context managers for debugging async operations.
"""

import asyncio
import functools
import time
from typing import Any, Callable, Optional, Dict, List
from contextlib import asynccontextmanager
from datetime import datetime
import traceback


class AsyncDebugger:
    """Debug and trace async operations with performance monitoring"""
    
    def __init__(self, logger: Optional[Any] = None):
        self.logger = logger
        self.operation_stack = []
        self.timing_data = {}
        self.error_data = {}
        self.operation_count = {}
        self.active_operations = {}
        
    def trace_async(self, operation_name: str = None):
        """Decorator to trace async function execution"""
        def decorator(func: Callable) -> Callable:
            @functools.wraps(func)
            async def wrapper(*args, **kwargs):
                op_name = operation_name or func.__name__
                start_time = time.time()
                operation_id = f"{op_name}_{start_time}"
                
                # Track active operations
                self.active_operations[operation_id] = {
                    'name': op_name,
                    'start_time': start_time,
                    'args': str(args)[:100],  # Truncate for safety
                    'kwargs': str(kwargs)[:100]
                }
                
                # Log start
                self._log_debug(f"Starting async operation: {op_name}")
                self.operation_stack.append(op_name)
                
                # Update operation count
                self.operation_count[op_name] = self.operation_count.get(op_name, 0) + 1
                
                try:
                    # Execute function
                    result = await func(*args, **kwargs)
                    
                    # Log success
                    duration = time.time() - start_time
                    self._log_debug(f"Completed {op_name} in {duration:.3f}s")
                    
                    # Store timing data
                    if op_name not in self.timing_data:
                        self.timing_data[op_name] = []
                    self.timing_data[op_name].append({
                        'duration': duration,
                        'timestamp': datetime.now().isoformat(),
                        'success': True
                    })
                    
                    if self.logger:
                        self.logger.log_async_operation(op_name, duration, True)
                        
                    return result
                    
                except Exception as e:
                    # Log failure
                    duration = time.time() - start_time
                    self._log_error(f"Failed {op_name} after {duration:.3f}s: {e}")
                    
                    # Store error data
                    if op_name not in self.error_data:
                        self.error_data[op_name] = []
                    self.error_data[op_name].append({
                        'duration': duration,
                        'timestamp': datetime.now().isoformat(),
                        'error': str(e),
                        'error_type': type(e).__name__,
                        'traceback': traceback.format_exc()
                    })
                    
                    # Store timing data with failure flag
                    if op_name not in self.timing_data:
                        self.timing_data[op_name] = []
                    self.timing_data[op_name].append({
                        'duration': duration,
                        'timestamp': datetime.now().isoformat(),
                        'success': False
                    })
                    
                    if self.logger:
                        self.logger.log_async_operation(op_name, duration, False)
                        
                    raise
                    
                finally:
                    # Clean up
                    if operation_id in self.active_operations:
                        del self.active_operations[operation_id]
                    if self.operation_stack and self.operation_stack[-1] == op_name:
                        self.operation_stack.pop()
                    
            return wrapper
        return decorator
        
    @asynccontextmanager
    async def trace_block(self, block_name: str):
        """Context manager to trace a block of async code"""
        start_time = time.time()
        self._log_debug(f"Entering block: {block_name}")
        self.operation_stack.append(block_name)
        
        # Track as active operation
        operation_id = f"{block_name}_{start_time}"
        self.active_operations[operation_id] = {
            'name': block_name,
            'start_time': start_time,
            'type': 'block'
        }
        
        try:
            yield self
        except Exception as e:
            duration = time.time() - start_time
            self._log_error(f"Block {block_name} failed after {duration:.3f}s: {e}")
            
            # Store error data
            if block_name not in self.error_data:
                self.error_data[block_name] = []
            self.error_data[block_name].append({
                'duration': duration,
                'timestamp': datetime.now().isoformat(),
                'error': str(e),
                'error_type': type(e).__name__
            })
            raise
        finally:
            duration = time.time() - start_time
            
            # Clean up
            if operation_id in self.active_operations:
                del self.active_operations[operation_id]
            if self.operation_stack and self.operation_stack[-1] == block_name:
                self.operation_stack.pop()
                
            self._log_debug(f"Exited block: {block_name} ({duration:.3f}s)")
            
            # Store timing data
            if block_name not in self.timing_data:
                self.timing_data[block_name] = []
            self.timing_data[block_name].append({
                'duration': duration,
                'timestamp': datetime.now().isoformat(),
                'success': True,
                'type': 'block'
            })
            
    def _log_debug(self, message: str):
        """Log debug message with stack context"""
        stack_str = " > ".join(self.operation_stack)
        full_message = f"[{stack_str}] {message}" if stack_str else message
        
        if self.logger:
            self.logger.debug(full_message)
        else:
            print(f"[AsyncDebug] {full_message}")
            
    def _log_error(self, message: str):
        """Log error message with stack context"""
        stack_str = " > ".join(self.operation_stack)
        full_message = f"[{stack_str}] {message}" if stack_str else message
        
        if self.logger:
            self.logger.error(full_message)
        else:
            print(f"[AsyncError] {full_message}")
            
    def get_performance_report(self) -> str:
        """Get performance report for all traced operations"""
        report = []
        report.append("\n" + "="*60)
        report.append("Async Operation Performance Report")
        report.append("="*60)
        
        if not self.timing_data:
            report.append("No operations traced yet.")
            return '\n'.join(report)
        
        # Overall statistics
        total_operations = sum(len(timings) for timings in self.timing_data.values())
        total_errors = sum(len(errors) for errors in self.error_data.values())
        
        report.append(f"\nTotal Operations: {total_operations}")
        report.append(f"Total Errors: {total_errors}")
        if total_operations > 0:
            error_rate = (total_errors / total_operations) * 100
            report.append(f"Error Rate: {error_rate:.1f}%")
        
        # Per-operation statistics
        report.append("\nOperation Details:")
        report.append("-" * 50)
        
        for op_name, timings in sorted(self.timing_data.items()):
            if not timings:
                continue
                
            durations = [t['duration'] for t in timings]
            successful = [t for t in timings if t.get('success', True)]
            failed = [t for t in timings if not t.get('success', True)]
            
            avg_time = sum(durations) / len(durations)
            min_time = min(durations)
            max_time = max(durations)
            
            report.append(f"\n{op_name}:")
            report.append(f"  Calls: {len(timings)} (Success: {len(successful)}, Failed: {len(failed)})")
            report.append(f"  Avg: {avg_time:.3f}s")
            report.append(f"  Min: {min_time:.3f}s")
            report.append(f"  Max: {max_time:.3f}s")
            
            # Show recent errors if any
            if op_name in self.error_data and self.error_data[op_name]:
                recent_errors = self.error_data[op_name][-3:]  # Last 3 errors
                report.append(f"  Recent Errors:")
                for error in recent_errors:
                    report.append(f"    - {error['error_type']}: {error['error'][:50]}...")
                    
        # Currently active operations
        if self.active_operations:
            report.append("\nCurrently Active Operations:")
            report.append("-" * 50)
            current_time = time.time()
            for op_id, op_info in self.active_operations.items():
                duration = current_time - op_info['start_time']
                report.append(f"  - {op_info['name']} (running for {duration:.1f}s)")
                
        report.append("="*60)
        
        return '\n'.join(report)
        
    def get_error_report(self) -> str:
        """Get detailed error report"""
        report = []
        report.append("\n" + "="*60)
        report.append("Async Operation Error Report")
        report.append("="*60)
        
        if not self.error_data:
            report.append("No errors recorded.")
            return '\n'.join(report)
            
        for op_name, errors in sorted(self.error_data.items()):
            report.append(f"\n{op_name} ({len(errors)} errors):")
            report.append("-" * 40)
            
            for i, error in enumerate(errors[-5:], 1):  # Show last 5 errors
                report.append(f"\n  Error {i}:")
                report.append(f"    Time: {error['timestamp']}")
                report.append(f"    Type: {error['error_type']}")
                report.append(f"    Message: {error['error']}")
                report.append(f"    Duration: {error['duration']:.3f}s")
                
                if 'traceback' in error and error['traceback']:
                    tb_lines = error['traceback'].split('\n')[:5]  # First 5 lines of traceback
                    report.append("    Traceback:")
                    for line in tb_lines:
                        if line.strip():
                            report.append(f"      {line}")
                            
        report.append("="*60)
        
        return '\n'.join(report)
        
    def get_operation_stack(self) -> List[str]:
        """Get current operation stack"""
        return self.operation_stack.copy()
        
    def clear_stats(self):
        """Clear all collected statistics"""
        self.timing_data.clear()
        self.error_data.clear()
        self.operation_count.clear()
        print("[AsyncDebugger] Statistics cleared")
        
    def get_slow_operations(self, threshold: float = 1.0) -> List[Dict[str, Any]]:
        """Get operations that exceeded the duration threshold"""
        slow_ops = []
        
        for op_name, timings in self.timing_data.items():
            for timing in timings:
                if timing['duration'] > threshold:
                    slow_ops.append({
                        'operation': op_name,
                        'duration': timing['duration'],
                        'timestamp': timing['timestamp'],
                        'success': timing.get('success', True)
                    })
                    
        # Sort by duration (slowest first)
        slow_ops.sort(key=lambda x: x['duration'], reverse=True)
        
        return slow_ops
        
    async def benchmark_operation(self, func: Callable, iterations: int = 10) -> Dict[str, Any]:
        """Benchmark an async operation with multiple iterations"""
        op_name = func.__name__
        durations = []
        errors = 0
        
        print(f"[Benchmark] Starting benchmark of {op_name} ({iterations} iterations)")
        
        for i in range(iterations):
            start_time = time.time()
            try:
                await func()
                duration = time.time() - start_time
                durations.append(duration)
            except Exception as e:
                duration = time.time() - start_time
                durations.append(duration)
                errors += 1
                print(f"[Benchmark] Iteration {i+1} failed: {e}")
                
        if durations:
            avg_duration = sum(durations) / len(durations)
            min_duration = min(durations)
            max_duration = max(durations)
            
            result = {
                'operation': op_name,
                'iterations': iterations,
                'successful': iterations - errors,
                'failed': errors,
                'avg_duration': avg_duration,
                'min_duration': min_duration,
                'max_duration': max_duration,
                'total_time': sum(durations)
            }
            
            print(f"[Benchmark] Completed: Avg={avg_duration:.3f}s, Min={min_duration:.3f}s, Max={max_duration:.3f}s")
            
            return result
        else:
            return {
                'operation': op_name,
                'iterations': iterations,
                'error': 'No successful iterations'
            }