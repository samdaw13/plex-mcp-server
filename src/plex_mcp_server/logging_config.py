import functools
import logging
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()


def setup_logging() -> logging.Logger:
    """Set up logging configuration for the application.

    Returns:
        Logger instance configured for the application
    """
    # Get environment settings
    debug_mode = os.environ.get("FASTMCP_DEBUG", "False").lower() == "true"
    environment = os.environ.get("ENVIRONMENT", "development").lower()
    log_to_file = (
        environment == "production" or os.environ.get("LOG_TO_FILE", "False").lower() == "true"
    )

    # Create logger
    logger = logging.getLogger("plex_mcp_server")
    logger.setLevel(logging.DEBUG if debug_mode else logging.INFO)

    # Clear any existing handlers
    logger.handlers.clear()

    # Create formatters
    detailed_formatter = logging.Formatter(
        # cspell:ignore levelname
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(funcName)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    simple_formatter = logging.Formatter(
        # cspell:ignore levelname
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG if debug_mode else logging.INFO)
    console_handler.setFormatter(simple_formatter)
    logger.addHandler(console_handler)

    # File handler for production
    if log_to_file:
        # Create logs directory if it doesn't exist
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)

        # Create log filename with timestamp
        log_filename = f"plex_mcp_{datetime.now().strftime('%Y%m%d')}.log"
        log_path = log_dir / log_filename

        # Create file handler
        file_handler = logging.FileHandler(log_path, mode="a")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(detailed_formatter)
        logger.addHandler(file_handler)

        logger.info(f"Logging to file: {log_path}")

    # Don't propagate to root logger
    logger.propagate = False

    return logger


# Create the global logger instance
logger = setup_logging()


def log_tool_call(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator to log MCP tool calls and responses.

    Logs the tool name, arguments, and response for debugging and monitoring.

    Args:
        func: The tool function to wrap

    Returns:
        Wrapped function with logging
    """

    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        tool_name = func.__name__
        logger.info(f"Tool called: {tool_name}")
        logger.debug(f"Tool {tool_name} arguments: args={args}, kwargs={kwargs}")

        try:
            # Call the actual tool function
            result = await func(*args, **kwargs)

            # Log the response type and status
            if hasattr(result, "model_dump"):
                result_dict = result.model_dump()
                result_type = type(result).__name__

                # Check if it's an error response
                if "Error" in result_type or (
                    hasattr(result, "message")
                    and result.message
                    and "error" in str(result.message).lower()
                ):
                    error_msg = result.message if hasattr(result, "message") else "Unknown error"
                    logger.warning(f"Tool {tool_name} returned error: {error_msg}")
                else:
                    # Check for explicit status field (some responses have it)
                    status = result_dict.get("status", None)
                    if status:
                        logger.info(f"Tool {tool_name} completed successfully (status: {status})")
                    else:
                        logger.info(f"Tool {tool_name} completed successfully")

                logger.debug(f"Tool {tool_name} response: {result_dict}")
            else:
                logger.info(f"Tool {tool_name} completed")
                logger.debug(f"Tool {tool_name} response: {result}")

            return result

        except Exception as e:
            logger.error(
                f"Tool {tool_name} raised exception: {type(e).__name__}: {str(e)}", exc_info=True
            )
            raise

    return wrapper
