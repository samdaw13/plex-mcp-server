# Logging Documentation

This document explains the logging configuration and how to use the logging features in the Plex MCP Server.

## Overview

The Plex MCP Server uses Python's built-in `logging` module for structured logging throughout the application. Logs can be output to the console and/or saved to files depending on the environment configuration.

## Configuration

Logging behavior is controlled by environment variables:

### Environment Variables

```bash
# Enable debug mode for more verbose logging
FASTMCP_DEBUG=False

# Set environment (production enables file logging automatically)
ENVIRONMENT=development

# Force file logging in any environment
LOG_TO_FILE=False
```

### Logging Modes

1. **Development Mode** (default)
   - Logs output to console only
   - Simple format: `timestamp | level | message`
   - Log level: INFO (or DEBUG if FASTMCP_DEBUG=True)

2. **Production Mode** (`ENVIRONMENT=production`)
   - Logs output to both console and file
   - File format includes more details: `timestamp | level | module | function:line | message`
   - Log files are saved to `logs/plex_mcp_YYYYMMDD.log`
   - Log level: INFO (or DEBUG if FASTMCP_DEBUG=True)

3. **Force File Logging** (`LOG_TO_FILE=True`)
   - Same as production mode, regardless of ENVIRONMENT setting

## Using the Logger

### In Modules

Import the logger at the top of your module:

```python
from ..logging_config import logger

# Then use it anywhere in your code
logger.info("Server started successfully")
logger.debug(f"Processing request with params: {params}")
logger.warning("Connection timeout, retrying...")
logger.error(f"Failed to connect: {error}", exc_info=True)
```

### Log Levels

- **DEBUG**: Detailed information for debugging (only shown when FASTMCP_DEBUG=True)
- **INFO**: General information about application flow
- **WARNING**: Warning messages for potentially problematic situations
- **ERROR**: Error messages when something goes wrong
- **CRITICAL**: Critical errors that may cause the application to fail

## MCP Tool Logging Decorator

The `@log_tool_call` decorator automatically logs when MCP tools are called and their responses.

### Usage

Apply the decorator to any MCP tool function:

```python
from ..logging_config import log_tool_call, logger

@mcp.tool(
    name="user_search_users",
    description="Search for users",
    tags={ToolTag.READ.value},
    annotations=ToolAnnotations(readOnlyHint=True),
)
@log_tool_call
async def user_search_users(search_term: str | None = None) -> UserSearchResponse | ErrorResponse:
    # Your tool implementation
    pass
```

### What Gets Logged

The decorator automatically logs:

1. **Tool Call**: `Tool called: user_search_users`
2. **Arguments** (DEBUG level): `Tool user_search_users arguments: args=(), kwargs={'search_term': 'john'}`
3. **Completion**: `Tool user_search_users completed successfully (status: success)`
4. **Response** (DEBUG level): Full response object
5. **Errors**: If the tool raises an exception, it's logged with full traceback

### Example Output

```
2025-01-20 14:32:15 | INFO     | Tool called: user_search_users
2025-01-20 14:32:15 | DEBUG    | Tool user_search_users arguments: args=(), kwargs={'search_term': 'john'}
2025-01-20 14:32:15 | INFO     | Tool user_search_users completed successfully (status: success)
2025-01-20 14:32:15 | DEBUG    | Tool user_search_users response: {'search_term': 'john', 'users_found': 3, ...}
```

## Applying the Decorator to All Tools

To add logging to all MCP tools in a module:

1. Import the decorator:
   ```python
   from ..logging_config import log_tool_call, logger
   ```

2. Apply it to each tool function after the `@mcp.tool()` decorator:
   ```python
   @mcp.tool(...)
   @log_tool_call
   async def my_tool(...):
       pass
   ```

## Log Files

When file logging is enabled:

- Logs are stored in the `logs/` directory (created automatically)
- One log file per day: `plex_mcp_YYYYMMDD.log`
- Log files use detailed formatting with function names and line numbers
- Old log files are not automatically deleted (you may want to set up log rotation)

## Best Practices

1. **Use appropriate log levels**:
   - `logger.debug()` for detailed diagnostic information
   - `logger.info()` for general flow tracking
   - `logger.warning()` for recoverable issues
   - `logger.error()` for errors that need attention

2. **Include context in log messages**:
   ```python
   # Good
   logger.info(f"Fetching library stats for: {library_name}")

   # Not as helpful
   logger.info("Fetching stats")
   ```

3. **Log exceptions with traceback**:
   ```python
   try:
       # code
   except Exception as e:
       logger.error(f"Operation failed: {e}", exc_info=True)
   ```

4. **Apply decorators consistently**:
   - All user-facing tools should use `@log_tool_call`
   - Helper functions can use manual logging

5. **Avoid logging sensitive data**:
   - Don't log passwords, tokens, or personal information
   - Truncate or mask sensitive values if necessary

## Troubleshooting

### Logs not appearing in file

Check:
1. Is `ENVIRONMENT=production` or `LOG_TO_FILE=True`?
2. Does the application have write permissions for the `logs/` directory?
3. Is the `FASTMCP_DEBUG` setting correct?

### Too much or too little output

Adjust the `FASTMCP_DEBUG` environment variable:
- `FASTMCP_DEBUG=False` - INFO level and above
- `FASTMCP_DEBUG=True` - DEBUG level and above (very verbose)

### Viewing production logs

```bash
# View today's log
tail -f logs/plex_mcp_$(date +%Y%m%d).log

# Search for errors
grep "ERROR" logs/plex_mcp_*.log

# View specific tool calls
grep "Tool called:" logs/plex_mcp_*.log
```
