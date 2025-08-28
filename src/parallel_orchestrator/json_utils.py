#!/usr/bin/env python3
"""
json_utils.py - JSON extraction and validation utilities
Extracted from parallel_agents_ml.py lines 991-1112
"""

import json
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


def extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract JSON from text that may contain other content.
    From lines 991-1029 of original file.
    
    Tries multiple strategies:
    1. Direct JSON parse
    2. Find JSON between { and } with bracket counting
    3. Clean up common JSON issues (trailing commas)
    """
    if not text:
        return None
        
    # Try direct parse first
    try:
        return json.loads(text)
    except:
        pass
    
    # Try to find JSON between { and }
    try:
        start = text.find('{')
        if start != -1:
            count = 0
            for i in range(start, len(text)):
                if text[i] == '{':
                    count += 1
                elif text[i] == '}':
                    count -= 1
                    if count == 0:
                        json_str = text[start:i+1]
                        # Clean up common JSON issues
                        json_str = json_str.replace('\n', ' ')
                        json_str = json_str.replace(',}', '}')
                        json_str = json_str.replace(',]', ']')
                        return json.loads(json_str)
    except:
        pass
    
    return None


def extract_and_validate_json(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract and validate JSON from text with proper schema validation.
    From lines 1031-1112 of original file.
    
    Validates:
    - Required fields: feedback_type, message
    - Valid feedback_type values
    - Valid category and priority values
    
    Args:
        text: Text that may contain JSON
        
    Returns:
        Validated JSON dict or None if invalid
    """
    if not text:
        logger.error("❌ JSON ENFORCEMENT ERROR: Empty text provided for JSON extraction")
        return None
    
    # First try to extract JSON
    json_data = extract_json_from_text(text)
    
    if not json_data:
        logger.error(f"❌ JSON ENFORCEMENT ERROR: Could not extract valid JSON from text")
        logger.error(f"   Text preview: {text[:200]}...")
        logger.error(f"   Expected format: {{'feedback_type': '...', 'message': '...'}}")
        return None
    
    # Validate required fields
    required_fields = ['feedback_type', 'message']
    missing_fields = []
    for field in required_fields:
        if field not in json_data:
            missing_fields.append(field)
    
    if missing_fields:
        logger.error(f"❌ JSON SCHEMA VALIDATION ERROR: Missing required fields: {missing_fields}")
        logger.error(f"   Received JSON: {json_data}")
        logger.error(f"   Required fields: {required_fields}")
        logger.error(f"   Expected format example:")
        logger.error(f"   {{")
        logger.error(f"     'feedback_type': 'optimization',")
        logger.error(f"     'message': 'Your feedback message here',")
        logger.error(f"     'category': 'performance',  # optional")
        logger.error(f"     'priority': 'high'  # optional")
        logger.error(f"   }}")
        return None
    
    # Validate feedback_type values
    valid_feedback_types = ['optimization', 'approved', 'continue', 'error']
    if json_data.get('feedback_type') not in valid_feedback_types:
        logger.error(f"❌ JSON SCHEMA VALIDATION ERROR: Invalid feedback_type value")
        logger.error(f"   Received: '{json_data.get('feedback_type')}'")
        logger.error(f"   Valid values: {valid_feedback_types}")
        logger.error(f"   Please use one of the valid feedback_type values")
        return None
    
    # Validate optional fields if present
    if 'category' in json_data:
        valid_categories = ['performance', 'memory', 'algorithm', 'general']
        if json_data['category'] not in valid_categories:
            logger.warning(f"⚠️ JSON VALIDATION WARNING: Invalid category '{json_data['category']}'")
            logger.warning(f"   Valid categories: {valid_categories}")
            logger.warning(f"   Using 'general' as fallback")
            json_data['category'] = 'general'
    
    if 'priority' in json_data:
        valid_priorities = ['high', 'normal', 'low', 'critical']
        if json_data['priority'] not in valid_priorities:
            logger.warning(f"⚠️ JSON VALIDATION WARNING: Invalid priority '{json_data['priority']}'")
            logger.warning(f"   Valid priorities: {valid_priorities}")
            logger.warning(f"   Using 'normal' as fallback")
            json_data['priority'] = 'normal'
    
    # Additional validation for message field
    if not isinstance(json_data.get('message'), str) or not json_data.get('message').strip():
        logger.error(f"❌ JSON SCHEMA VALIDATION ERROR: 'message' field must be a non-empty string")
        logger.error(f"   Received message: {json_data.get('message')}")
        return None
    
    logger.info(f"✅ Successfully validated JSON feedback: type={json_data.get('feedback_type')}, category={json_data.get('category', 'general')}")
    return json_data