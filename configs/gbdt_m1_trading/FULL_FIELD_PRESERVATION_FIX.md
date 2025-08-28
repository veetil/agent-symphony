# Full Field Preservation Fix for PE Feedback

## Problem Identified

The PE agent provides rich feedback with additional fields beyond the basic 4 fields, but these were being stripped during task creation:

**Fields Being Preserved (Original):**
- `feedback_type`
- `message`
- `category`
- `priority`

**Fields Being Lost:**
- `research_insights` - Array of research findings
- `optimization_suggestions` - Array of specific optimization tips
- `benchmark_targets` - Object with performance goals
- `termination_signal` - Boolean for workflow control
- `is_error` - Boolean for error tracking
- Any other custom fields the PE agent might add

## Solution Implemented

### 1. **Task Creation Updates** (`agent_runners.py`)

Instead of extracting only 4 fields:
```python
# OLD CODE - Only 4 fields
"data": {
    "message": message,
    "category": category,
    "feedback_type": feedback_type,
    "priority": priority
}
```

Now preserving ALL fields:
```python
# NEW CODE - ALL fields preserved
task_data = pe_feedback.copy()  # Include ALL fields

# Ensure required fields are present
task_data['message'] = message
task_data['category'] = category
task_data['feedback_type'] = feedback_type
task_data['priority'] = priority

"data": task_data  # Now includes ALL PE feedback fields
```

### 2. **Hook Script Updates** (`hook_manager.py`)

Enhanced the hook scripts to extract and format ALL fields:

```python
# Extract additional fields provided by PE agent
research_insights = task_data.get("research_insights", [])
optimization_suggestions = task_data.get("optimization_suggestions", [])
benchmark_targets = task_data.get("benchmark_targets", {})
termination_signal = task_data.get("termination_signal", False)
is_error = task_data.get("is_error", False)
```

And format them in the feedback message:

```python
# Include research insights if provided
if research_insights:
    formatted_feedback += "\\n\\n📚 RESEARCH INSIGHTS:"
    for idx, insight in enumerate(research_insights, 1):
        formatted_feedback += f"\\n{idx}. {insight}"

# Include optimization suggestions if provided
if optimization_suggestions:
    formatted_feedback += "\\n\\n💡 OPTIMIZATION SUGGESTIONS:"
    for idx, suggestion in enumerate(optimization_suggestions, 1):
        formatted_feedback += f"\\n{idx}. {suggestion}"

# Include benchmark targets if provided
if benchmark_targets:
    formatted_feedback += "\\n\\n🎯 BENCHMARK TARGETS:"
    for key, value in benchmark_targets.items():
        formatted_feedback += f"\\n- {key}: {value}"
```

### 3. **Logging Enhancements**

Added logging to show which additional fields are being provided:

```python
# Log ALL fields provided by PE agent
all_fields = list(pe_feedback.keys())
standard_fields = ['feedback_type', 'message', 'category', 'priority']
extra_fields = [f for f in all_fields if f not in standard_fields]
if extra_fields:
    logger.info(f"📋 Additional PE fields provided: {', '.join(extra_fields)}")
```

## Benefits

1. **No Information Loss**: All PE agent insights are preserved and passed to the Coder
2. **Richer Feedback**: Coder receives research insights, specific suggestions, and benchmarks
3. **Extensible**: Any new fields added by PE agent are automatically preserved
4. **Better Formatting**: Hook messages now show all information in organized sections
5. **Backward Compatible**: Still ensures required fields are present

## Example: Before vs After

### Before (Limited Fields):
```
➡️ PE AGENT FEEDBACK
Type: CONTINUE
Category: ARCHITECTURE
Priority: HIGH

Initial project setup looks good. CMakeLists.txt has correct M1-specific flags. However, implementation needs to begin...
```

### After (All Fields):
```
➡️ PE AGENT FEEDBACK
Type: CONTINUE
Category: ARCHITECTURE
Priority: HIGH

Initial project setup looks good. CMakeLists.txt has correct M1-specific flags. However, implementation needs to begin...

📚 RESEARCH INSIGHTS:
1. M1's unified memory architecture eliminates CPU-GPU memory transfer overhead
2. ARM NEON supports 128-bit SIMD operations ideal for histogram calculations
3. Apple's Accelerate framework provides optimized BLAS/LAPACK for M1
4. Histogram-based algorithms like LightGBM achieve 10-20x speedup over exact methods
5. Financial tick data often has high cardinality requiring efficient binning strategies

💡 OPTIMIZATION SUGGESTIONS:
1. Use aligned_alloc(64, size) for cache-line aligned memory allocation
2. Implement feature binning with 256 bins default (fits in NEON registers)
3. Use std::hardware_destructive_interference_size for padding to avoid false sharing
4. Consider Apple's vecLib for matrix operations instead of manual NEON
5. Implement gradient/hessian histogram updates using NEON vaddq_f32 operations

🎯 BENCHMARK TARGETS:
- latency_ms: 0.1
- throughput_predictions_per_sec: 1000000
```

## Testing

To verify the fix is working:

1. Check logs for "Additional PE fields provided" messages
2. Examine Redis tasks to confirm all fields are present
3. Look at hook injection output to see formatted additional fields
4. Monitor Coder's response to ensure it's using the extra information

## Future Considerations

1. **Schema Evolution**: As PE agents add new fields, they're automatically included
2. **Field-Specific Handling**: Could add special formatting for certain field types
3. **Coder Integration**: Ensure Coder agent knows how to use these additional fields
4. **Monitoring**: Track which fields are most useful for optimization