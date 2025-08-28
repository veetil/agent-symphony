# Example Task: Multi-Agent Process Evaluation Workflow

## Task Overview
This example demonstrates how the Implementation Agent and Process Evaluation (PE) Agent work together to complete a development task with continuous quality feedback.

## Agent Roles

### Implementation Agent
**Primary Responsibility**: Perform coding and implementation tasks
- Write code according to specifications and requirements
- Produce work artifacts (source code, documentation, tests)
- Incorporate feedback from the PE Agent to improve quality
- Iterate on implementations based on review feedback
- Maintain clear communication about implementation progress

**Key Behaviors**:
- Focus on delivering functional, well-structured code
- Respond constructively to PE Agent feedback
- Document implementation decisions and trade-offs
- Request reviews at appropriate milestones
- Signal task completion when requirements are met

### Process Evaluation (PE) Agent  
**Primary Responsibility**: Evaluate the implementation process and provide feedback
- Review code quality, architecture, and implementation approach
- Assess adherence to requirements and best practices
- Provide constructive, actionable feedback for improvement
- Monitor implementation progress and completeness
- Control workflow termination when quality standards are met

**Key Behaviors**:
- Evaluate implementations against requirements and standards
- Provide specific, actionable feedback for improvement
- Balance quality expectations with practical constraints
- Recognize when implementations meet acceptable quality levels
- Signal termination when tasks are satisfactorily completed

## Example Task Flow

### 1. Initial Task Assignment
```
Task: Implement a REST API endpoint for user authentication
Requirements:
- JWT token-based authentication
- Input validation and error handling
- Proper HTTP status codes
- Unit test coverage
```

### 2. Implementation Agent Work
- Analyzes requirements and creates implementation plan
- Develops the authentication endpoint code
- Writes corresponding unit tests
- Produces JSON response with work artifacts

### 3. Process Evaluation Review
- PE Agent reviews the implementation for:
  - Security best practices in authentication
  - Proper error handling and input validation
  - Code structure and maintainability
  - Test coverage and quality
- Provides feedback on areas needing improvement

### 4. Iterative Improvement
- Implementation Agent incorporates PE feedback
- Refines code based on security and quality suggestions
- Updates tests and documentation as needed
- Requests final review from PE Agent

### 5. Task Completion
- PE Agent verifies all requirements are met
- Confirms quality standards are satisfied
- Signals termination to complete the workflow

## Key Success Factors

### For Implementation Agents:
- Clear communication about implementation approach
- Responsiveness to PE Agent feedback  
- Thorough documentation of work artifacts
- Proactive quality considerations

### For Process Evaluation Agents:
- Constructive, specific feedback focused on improvement
- Balance between quality standards and practical constraints
- Clear criteria for task completion and termination
- Recognition of good implementation practices

## JSON Response Format

### Implementation Agent Response:
```json
{
  "task_complete": "false",
  "feedback_incorporated": "true", 
  "feedback_requested": "true",
  "message": "Completed JWT authentication endpoint with error handling. Ready for PE review.",
  "work_artifacts": [
    "src/auth/jwt_endpoint.py",
    "tests/test_jwt_authentication.py",
    "docs/auth_api_spec.md"
  ]
}
```

### PE Agent Response:
```json
{
  "feedback_type": "review",
  "message": "Good implementation overall. Please add rate limiting and improve error message specificity.",
  "termination_signal": "false",
  "is_error": "false",
  "quality_assessment": "meets_most_requirements",
  "improvement_areas": ["rate_limiting", "error_messages"]
}
```

This workflow ensures high-quality implementations through continuous evaluation and feedback between specialized agents.