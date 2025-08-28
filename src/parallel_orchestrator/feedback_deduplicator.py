"""
Feedback deduplication utilities for PE agent feedback processing.
Prevents duplicate task creation when feedback appears in both file and JSONL.
"""

import hashlib
import json
import logging
from typing import Dict, Any, Set, Optional
from difflib import SequenceMatcher
from datetime import datetime

logger = logging.getLogger(__name__)


class FeedbackDeduplicator:
    """
    Handles deduplication of PE feedback to prevent duplicate task creation.
    Uses content hashing and similarity matching to identify duplicates.
    """
    
    def __init__(self, redis_client=None):
        """
        Initialize deduplicator with optional Redis for persistence.
        
        Args:
            redis_client: Optional Redis client for persistent cache
        """
        self.redis_client = redis_client
        self.cache_key = "pe_feedback:processed_hashes"
        self.recent_key = "pe_feedback:recent_messages"
        self.cache_ttl = 3600  # 1 hour
        self.similarity_threshold = 0.95  # 95% similarity threshold
        
        # In-memory cache as fallback
        self.memory_cache: Set[str] = set()
        self.recent_messages: list = []
        self.max_recent = 20  # Keep last 20 messages for similarity check
        
    def get_feedback_hash(self, feedback_data: Dict[str, Any]) -> str:
        """
        Create a content hash for deduplication.
        
        Args:
            feedback_data: The feedback dictionary
            
        Returns:
            MD5 hash of the normalized content
        """
        # Extract key fields that define unique feedback
        key_content = {
            'message': feedback_data.get('message', ''),
            'feedback_type': feedback_data.get('feedback_type', ''),
            'category': feedback_data.get('category', ''),
            # Don't include priority as it might change
        }
        
        # Create hash of normalized content
        content_str = json.dumps(key_content, sort_keys=True)
        content_hash = hashlib.md5(content_str.encode()).hexdigest()
        
        logger.debug(f"Generated hash {content_hash} for feedback: {key_content.get('message', '')[:50]}...")
        return content_hash
    
    def is_similar_feedback(self, feedback1: Dict[str, Any], feedback2: Dict[str, Any]) -> bool:
        """
        Check if two feedbacks are substantially similar.
        
        Args:
            feedback1: First feedback dictionary
            feedback2: Second feedback dictionary
            
        Returns:
            True if similarity >= threshold (95%)
        """
        # Compare messages (main content)
        msg1 = feedback1.get('message', '')
        msg2 = feedback2.get('message', '')
        
        # Also check feedback type
        type1 = feedback1.get('feedback_type', '')
        type2 = feedback2.get('feedback_type', '')
        
        # Types must match exactly
        if type1 != type2:
            return False
        
        # Calculate message similarity
        similarity = SequenceMatcher(None, msg1, msg2).ratio()
        
        if similarity >= self.similarity_threshold:
            logger.debug(f"Found similar feedback (similarity: {similarity:.2%})")
            return True
            
        return False
    
    def is_duplicate(self, feedback_data: Dict[str, Any]) -> bool:
        """
        Check if feedback has been processed before.
        
        Args:
            feedback_data: The feedback to check
            
        Returns:
            True if this is a duplicate
        """
        # Get content hash
        content_hash = self.get_feedback_hash(feedback_data)
        
        # Check Redis cache if available
        if self.redis_client:
            try:
                # Need to access the actual Redis client, not the wrapper
                redis_client = self.redis_client.client if hasattr(self.redis_client, 'client') else self.redis_client
                
                if redis_client.sismember(self.cache_key, content_hash):
                    logger.info("Found exact duplicate in Redis cache")
                    return True
                    
                # Check recent messages for similarity
                recent_json = redis_client.lrange(self.recent_key, 0, -1)
                for recent_str in recent_json:
                    try:
                        recent_feedback = json.loads(recent_str)
                        if self.is_similar_feedback(feedback_data, recent_feedback):
                            logger.info("Found similar feedback in Redis recent cache")
                            return True
                    except:
                        continue
                        
            except Exception as e:
                logger.error(f"Redis error in deduplication check: {e}")
                # Fall back to memory cache
        
        # Check memory cache
        if content_hash in self.memory_cache:
            logger.info("Found exact duplicate in memory cache")
            return True
            
        # Check recent messages for similarity
        for recent_feedback in self.recent_messages:
            if self.is_similar_feedback(feedback_data, recent_feedback):
                logger.info("Found similar feedback in memory recent cache")
                return True
                
        return False
    
    def mark_processed(self, feedback_data: Dict[str, Any]) -> None:
        """
        Mark feedback as processed to prevent future duplicates.
        
        Args:
            feedback_data: The feedback that was processed
        """
        content_hash = self.get_feedback_hash(feedback_data)
        
        # Add to Redis if available
        if self.redis_client:
            try:
                # Need to access the actual Redis client, not the wrapper
                redis_client = self.redis_client.client if hasattr(self.redis_client, 'client') else self.redis_client
                
                # Add hash to set
                redis_client.sadd(self.cache_key, content_hash)
                redis_client.expire(self.cache_key, self.cache_ttl)
                
                # Add to recent messages list
                feedback_json = json.dumps(feedback_data)
                redis_client.lpush(self.recent_key, feedback_json)
                redis_client.ltrim(self.recent_key, 0, self.max_recent - 1)
                redis_client.expire(self.recent_key, self.cache_ttl)
                
                logger.debug(f"Marked feedback as processed in Redis: {content_hash}")
                
            except Exception as e:
                logger.error(f"Redis error in mark_processed: {e}")
                # Fall back to memory cache
        
        # Always update memory cache as backup
        self.memory_cache.add(content_hash)
        
        # Add to recent messages
        self.recent_messages.append(feedback_data)
        if len(self.recent_messages) > self.max_recent:
            self.recent_messages.pop(0)
            
        logger.info(f"Marked feedback as processed: {feedback_data.get('feedback_type', 'unknown')} - {content_hash[:8]}...")
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get deduplication statistics.
        
        Returns:
            Dictionary with cache statistics
        """
        stats = {
            "memory_cache_size": len(self.memory_cache),
            "recent_messages_count": len(self.recent_messages),
            "similarity_threshold": self.similarity_threshold
        }
        
        if self.redis_client:
            try:
                # Need to access the actual Redis client, not the wrapper
                redis_client = self.redis_client.client if hasattr(self.redis_client, 'client') else self.redis_client
                
                stats["redis_cache_size"] = redis_client.scard(self.cache_key)
                stats["redis_recent_count"] = redis_client.llen(self.recent_key)
            except:
                stats["redis_available"] = False
        
        return stats


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract JSON from text that might contain additional content.
    
    Args:
        text: Text that might contain JSON
        
    Returns:
        Extracted JSON dictionary or None
    """
    if not text:
        return None
        
    # Try direct parsing first
    try:
        return json.loads(text)
    except:
        pass
    
    # Try to find JSON between braces
    start = text.find('{')
    end = text.rfind('}')
    
    if start != -1 and end != -1 and start < end:
        try:
            json_str = text[start:end+1]
            return json.loads(json_str)
        except:
            pass
    
    # Try to find JSON in code blocks
    import re
    code_block_pattern = r'```(?:json)?\s*\n?(.*?)\n?```'
    matches = re.findall(code_block_pattern, text, re.DOTALL)
    
    for match in matches:
        try:
            return json.loads(match)
        except:
            continue
    
    return None