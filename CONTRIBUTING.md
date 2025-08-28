# Contributing to Agent Symphony

Thank you for your interest in contributing to Agent Symphony! This document provides guidelines for contributing to our multi-agent orchestration system.

## System Overview

Agent Symphony is a sophisticated multi-agent system that coordinates:
- **Implementation Agents**: Execute coding and implementation tasks
- **Process Evaluation (PE) Agents**: Review work quality and control workflow completion

## Development Environment Setup

### Prerequisites
- Python 3.8+
- Redis server (localhost:6379)
- Claude CLI installed and configured
- Git for version control

### Installation
1. Clone the repository
2. Install dependencies: `pip install -r requirements.txt`
3. Configure Claude CLI with valid API credentials
4. Ensure Redis server is running and accessible

### Development Database
- All development should use Redis DB 15 to avoid conflicts
- Test configurations should specify `db: 15` in Redis connections

## Code Organization

```
src/
├── parallel_orchestrator/     # Main orchestration system
├── agents/                   # Agent implementation classes  
├── polling/                  # Token-based polling system
├── monitoring/               # Logging and debugging tools
├── hooks/                    # Real-time feedback system
└── models/                   # Data structures and schemas

configs/                      # Configuration templates
tests/                       # Test suites (unit and integration)
```

## Contributing Guidelines

### Code Quality Standards
- Follow PEP 8 Python style guidelines
- Include comprehensive docstrings for all functions and classes
- Maintain high test coverage for new features
- Use type hints where appropriate

### Agent Development Guidelines

#### Implementation Agents
- Focus on task execution and artifact production
- Implement proper JSON response formatting
- Include error handling and recovery mechanisms
- Document work artifacts clearly

#### Process Evaluation (PE) Agents
- Emphasize quality assessment and feedback generation
- Implement structured evaluation criteria
- Provide actionable, constructive feedback
- Control workflow termination appropriately

### JSON Schema Requirements

#### Implementation Agent Responses
Required fields:
- `task_complete`: Boolean completion status
- `feedback_incorporated`: Boolean feedback processing status  
- `feedback_requested`: Boolean feedback request flag
- `message`: Human-readable status message
- `work_artifacts`: Structured work output

#### Process Evaluation Agent Responses  
Required fields:
- `feedback_type`: Categorized feedback type
- `message`: Detailed feedback content
- `termination_signal`: Boolean workflow control
- `is_error`: Boolean error condition flag
- All input fields must be preserved

### Testing Requirements

#### Unit Tests
- Test individual components in isolation
- Mock external dependencies (Redis, Claude CLI)
- Verify JSON schema compliance
- Test error handling and edge cases

#### Integration Tests
- Test agent interactions through Redis
- Verify end-to-end workflow execution
- Test with real Claude CLI integration
- Validate session persistence and recovery

### Configuration Management
- Use YAML configuration files for all agents
- Document all configuration parameters
- Provide example configurations for common use cases
- Version control all configuration templates

## Submission Process

### Pull Request Requirements
1. **Clear Description**: Explain the problem and solution
2. **Test Coverage**: Include appropriate tests for changes
3. **Documentation**: Update relevant documentation files
4. **Configuration**: Provide example configurations if needed
5. **Backwards Compatibility**: Ensure existing workflows continue to function

### Code Review Process
1. All contributions require code review
2. Focus on:
   - Code quality and maintainability
   - Agent interaction patterns
   - JSON schema compliance
   - Test coverage and quality
   - Documentation completeness

### Branch Strategy
- Use feature branches for all development
- Branch naming: `feature/description` or `bugfix/description`
- Keep branches focused and atomic
- Rebase before submitting pull requests

## Debugging and Monitoring

### Development Tools
- Enable verbose logging during development
- Use Redis monitoring tools: `redis-cli -n 15 monitor`
- Preserve log files for debugging: `symphony.log`
- Monitor conversation logs: `/tmp/expt_polling_1/*_conversation.jsonl`

### Common Development Issues
1. **JSON Validation**: Ensure proper field formatting
2. **Redis Connections**: Verify DB 15 usage
3. **Polling Integration**: Check token file accessibility
4. **Hook System**: Ensure executable permissions
5. **Session Management**: Test persistence across restarts

## Performance Considerations

### Resource Management
- Monitor Redis memory usage during development
- Clean up test data regularly
- Optimize polling intervals for performance
- Consider timeout settings for long-running operations

### Scalability
- Design for multiple concurrent agent instances
- Consider Redis clustering for production deployments
- Implement proper error recovery mechanisms
- Test with realistic workload scenarios

## Documentation Standards

### Code Documentation
- Comprehensive docstrings for all public interfaces
- Inline comments for complex logic
- Type hints for function parameters and returns
- Examples in docstrings where helpful

### User Documentation
- Update relevant markdown files for feature changes
- Provide configuration examples
- Document new command-line options
- Include troubleshooting information

## Process Evaluation Agent Guidelines

When contributing to Process Evaluation (PE) Agent functionality:

### Quality Assessment Focus
- Implement clear evaluation criteria
- Provide specific, actionable feedback
- Balance quality standards with practical constraints
- Document evaluation methodologies

### Feedback Generation
- Structure feedback for maximum usefulness
- Include both positive recognition and improvement areas
- Provide context for feedback recommendations
- Maintain consistent feedback formatting

### Termination Control
- Implement clear completion criteria
- Provide transparency in termination decisions
- Allow for iterative improvement cycles
- Document decision-making processes

## Community Guidelines

### Communication
- Use clear, professional communication
- Provide constructive feedback in reviews
- Ask questions when requirements are unclear
- Share knowledge and best practices

### Collaboration
- Respect diverse perspectives and approaches
- Focus on system improvement over individual preferences
- Acknowledge contributions and assistance
- Maintain a welcoming environment for new contributors

## Release Process

### Version Management
- Follow semantic versioning (MAJOR.MINOR.PATCH)
- Document breaking changes clearly
- Maintain backwards compatibility when possible
- Tag releases with appropriate version numbers

### Release Documentation
- Update CHANGELOG.md for each release
- Document new features and improvements
- Include migration guides for breaking changes
- Update configuration examples as needed

## Getting Help

### Resources
- Review existing documentation in the repository
- Check test cases for usage examples
- Examine configuration templates
- Review recent pull requests for patterns

### Support Channels
- Create issues for bug reports
- Use discussions for questions and feature requests
- Tag maintainers for urgent issues
- Provide detailed reproduction steps for problems

Thank you for contributing to Agent Symphony and helping improve our multi-agent orchestration system!