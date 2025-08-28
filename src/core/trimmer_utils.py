#!/usr/bin/env python3
"""
JSONL trimmer utilities for PE-Coder v2.
Implements character-based JSONL trimming with configurable thresholds.
"""

import os
import sys
import shutil
import time
import json
import logging
from pathlib import Path
from typing import Optional, List

# We'll implement our own trimming functions instead of relying on external module

logger = logging.getLogger(__name__)


def trim_all_long_strings(obj, max_length=2000):
    """Recursively trim any string value > max_length."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, str) and len(value) > max_length:
                obj[key] = value[:max_length] + "..."
            else:
                trim_all_long_strings(value, max_length)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, str) and len(item) > max_length:
                obj[i] = item[:max_length] + "..."
            else:
                trim_all_long_strings(item, max_length)


def process_jsonl_file(input_file, output_file, preserve_last=50, max_value_length=2000):
    """Process JSONL file and trim all strings > max_value_length, except in last N lines."""
    import json
    
    # First, count total lines
    with open(input_file, 'r') as f:
        total_lines = sum(1 for line in f if line.strip())
    
    preserve_after = max(0, total_lines - preserve_last)  # Don't trim lines after this
    
    logger.debug(f"Processing JSONL: {total_lines} lines, preserving last {preserve_last}")
    
    trimmed_count = 0
    
    with open(input_file, 'r') as infile, open(output_file, 'w') as outfile:
        for line_num, line in enumerate(infile, 1):
            line = line.strip()
            if not line:
                outfile.write('\n')
                continue
            
            try:
                # Parse JSON
                obj = json.loads(line)
                
                # Check if we should preserve this line
                if line_num > preserve_after:
                    # This is one of the last N lines, don't trim
                    outfile.write(line + '\n')
                    continue
                
                # Count strings that need trimming
                before_size = len(json.dumps(obj))
                
                # Trim all strings > max_value_length
                trim_all_long_strings(obj, max_value_length)
                
                after_size = len(json.dumps(obj))
                if after_size < before_size:
                    trimmed_count += 1
                
                # Write trimmed object
                outfile.write(json.dumps(obj) + '\n')
                
            except json.JSONDecodeError:
                # If not valid JSON, write as-is
                outfile.write(line + '\n')
    
    logger.debug(f"Trimmed {trimmed_count} lines with strings > {max_value_length} chars")
    return trimmed_count > 0


class JSONLTrimmer:
    """Manages JSONL file trimming with character-based thresholds."""
    
    def __init__(self, 
                 char_threshold: int = 600_000,
                 preserve_lines: int = 50,
                 max_value_length: int = 2000):
        """Initialize JSONL trimmer.
        
        Args:
            char_threshold: File size threshold in characters (600k default)
            preserve_lines: Number of lines to preserve at end (50 default)
            max_value_length: Maximum string value length (2000 default)
        """
        self.char_threshold = char_threshold
        self.preserve_lines = preserve_lines
        self.max_value_length = max_value_length
        self.claude_dir = Path.home() / '.claude' / 'projects'
    
    def find_recent_jsonl_files(self, hours: int = 2) -> List[Path]:
        """Find all JSONL files modified within last N hours."""
        if not self.claude_dir.exists():
            return []
            
        cutoff_time = time.time() - (hours * 3600)
        recent_files = []
        
        try:
            for jsonl_file in self.claude_dir.rglob('*.jsonl'):
                if jsonl_file.stat().st_mtime > cutoff_time:
                    recent_files.append(jsonl_file)
        except Exception as e:
            logger.warning(f"Error scanning for JSONL files: {e}")
            
        return recent_files
    
    def find_session_jsonl(self, session_id: str) -> Optional[Path]:
        """Find specific session JSONL by ID."""
        if not session_id:
            return None
            
        logger.debug(f"Looking for session {session_id} JSONL in {self.claude_dir}")
        
        # Direct pattern match
        pattern = f"**/{session_id}.jsonl"
        matches = list(self.claude_dir.glob(pattern))
        logger.debug(f"Pattern {pattern} found {len(matches)} matches")
        
        if matches:
            # Return most recently modified if multiple
            found_path = max(matches, key=lambda p: p.stat().st_mtime)
            logger.info(f"📁 Found session JSONL: {found_path}")
            return found_path
        
        # Fallback: search in recent files
        logger.debug("No direct match, searching recent files...")
        recent = self.find_recent_jsonl_files()
        logger.debug(f"Found {len(recent)} recent JSONL files")
        for f in recent:
            if session_id in f.stem:
                logger.info(f"📁 Found session JSONL in recent files: {f}")
                return f
        
        # Handle macOS /tmp symlink
        if str(self.claude_dir).startswith('/tmp/'):
            real_path = Path(str(self.claude_dir).replace('/tmp/', '/private/tmp/'))
            if real_path.exists():
                matches = list(real_path.glob(f"**/{session_id}.jsonl"))
                if matches:
                    found_path = max(matches, key=lambda p: p.stat().st_mtime)
                    logger.info(f"📁 Found session JSONL via macOS path: {found_path}")
                    return found_path
        
        logger.warning(f"❌ Could not find JSONL for session {session_id}")
        return None
    
    def should_trim_jsonl(self, jsonl_path: Path) -> bool:
        """Check if JSONL file exceeds character threshold."""
        try:
            return jsonl_path.stat().st_size > self.char_threshold
        except Exception:
            return False
    
    def _get_next_backup_path(self, jsonl_path: Path) -> Path:
        """Get next available backup path (.bk1, .bk2, .bk3, etc)."""
        base = jsonl_path.with_suffix('.jsonl')
        i = 1
        while True:
            backup_path = base.with_suffix(f'.jsonl.bk{i}')
            if not backup_path.exists():
                return backup_path
            i += 1
    
    def trim_jsonl_file(self, jsonl_path: Path) -> bool:
        """Trim JSONL file if it exceeds threshold.
        
        Returns:
            True if file was trimmed, False otherwise
        """
        if not jsonl_path.exists():
            logger.warning(f"JSONL file not found: {jsonl_path}")
            return False
            
        file_size = jsonl_path.stat().st_size
        if not self.should_trim_jsonl(jsonl_path):
            logger.info(f"✅ JSONL size OK: {file_size:,} chars (threshold: {self.char_threshold:,})")
            return False
        
        
        logger.warning(f"⚠️ JSONL exceeds {self.char_threshold:,} chars: {file_size:,} - will trim {jsonl_path}")
        
        try:
            # Create backup with incremental naming
            backup_path = self._get_next_backup_path(jsonl_path)
            shutil.copy2(jsonl_path, backup_path)
            logger.info(f"📦 Backed up to: {backup_path}")
            
            # Create temp output file
            temp_path = jsonl_path.with_suffix('.jsonl.tmp')
            
            # Log before trimming
            original_size = jsonl_path.stat().st_size
            
            # Apply trimming using our own function with configurable max_value_length
            process_jsonl_file(
                input_file=str(jsonl_path),
                output_file=str(temp_path),
                preserve_last=self.preserve_lines,
                max_value_length=self.max_value_length
            )
            
            # Verify temp file was created
            if not temp_path.exists():
                logger.error("Trimming failed - no output file created")
                return False
            
            # Replace original with trimmed
            shutil.move(temp_path, jsonl_path)
            
            # Log results
            final_size = jsonl_path.stat().st_size
            reduction = (1 - final_size / original_size) * 100
            logger.info(f"✅ Trimmed JSONL: {original_size:,} → {final_size:,} chars ({reduction:.1f}% reduction)")
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Error trimming JSONL: {e}")
            # Clean up temp file if it exists
            if 'temp_path' in locals() and temp_path.exists():
                temp_path.unlink()
            return False
    
    def trim_session_if_needed(self, session_id: str) -> bool:
        """Find and trim session JSONL if needed.
        
        Returns:
            True if trimming was performed, False otherwise
        """
        jsonl_path = self.find_session_jsonl(session_id)
        if not jsonl_path:
            logger.debug(f"No JSONL found for session {session_id}")
            return False
            
        return self.trim_jsonl_file(jsonl_path)


# Convenience function for direct use
def trim_large_jsonl(session_id: str, 
                     char_threshold: int = 600_000,
                     preserve_lines: int = 50) -> bool:
    """Trim a session's JSONL if it exceeds the character threshold.
    
    Args:
        session_id: Claude session ID
        char_threshold: Size threshold in characters
        preserve_lines: Number of lines to preserve at end
        
    Returns:
        True if trimming was performed, False otherwise
    """
    trimmer = JSONLTrimmer(
        char_threshold=char_threshold,
        preserve_lines=preserve_lines
    )
    return trimmer.trim_session_if_needed(session_id)