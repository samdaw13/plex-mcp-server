# ruff: noqa: E402 - Top level imports
# pyright: reportUnusedImport=none
import os
import time
from typing import Any

from fastmcp import FastMCP
from plexapi.myplex import MyPlexAccount
from plexapi.server import PlexServer

from ..logging_config import logger

# Add dotenv for .env file support
try:
    from dotenv import load_dotenv

    # Load environment variables from .env file
    load_dotenv()
    logger.info("Successfully loaded environment variables from .env file")
except ImportError:
    logger.warning(
        "python-dotenv not installed. Environment variables won't be loaded from .env file. "
        "Install with: pip install python-dotenv"
    )

# Initialize FastMCP server
mcp = FastMCP[Any]("plex-server")

# Global variables for Plex connection
plex_url = os.environ.get("PLEX_URL", "")
plex_token = os.environ.get("PLEX_TOKEN", "")
plex_server: PlexServer | None = None
last_connection_time: float = 0.0
CONNECTION_TIMEOUT = 30  # seconds
SESSION_TIMEOUT = 60 * 30  # 30 minutes


def connect_to_plex() -> PlexServer:
    """Connect to Plex server using environment variables or stored credentials.

    Returns a PlexServer instance with automatic reconnection if needed.
    """
    global plex_server, last_connection_time
    current_time = time.time()

    # Check if we have a valid connection
    if plex_server is not None and current_time - last_connection_time < SESSION_TIMEOUT:
        # Verify the connection is still alive with a simple request
        try:
            # Simple API call to verify the connection
            plex_server.library.sections()
            last_connection_time = current_time
            return plex_server
        except Exception:
            # Connection failed, reset and create a new one
            plex_server = None

    # Create a new connection
    max_retries = 3
    retry_delay = 2  # seconds

    for attempt in range(max_retries):
        try:
            # Try connecting directly with a token
            if plex_token:
                plex_server = PlexServer(plex_url, plex_token, timeout=CONNECTION_TIMEOUT)
                last_connection_time = current_time
                return plex_server

            # If no direct connection, try with MyPlex account
            username = os.environ.get("PLEX_USERNAME")
            password = os.environ.get("PLEX_PASSWORD")
            server_name = os.environ.get("PLEX_SERVER_NAME")

            if username and password and server_name:
                account = MyPlexAccount(username, password)
                # Use the plex_token if available to avoid resource.connect()
                # which can be problematic
                for resource in account.resources():
                    if (
                        resource.name.lower() == server_name.lower()
                        and resource.provides == "server"
                        and resource.connections
                    ):
                        # Try each connection until one works
                        for connection in resource.connections:
                            try:
                                plex_server = PlexServer(
                                    connection.uri,
                                    account.authenticationToken,
                                    timeout=CONNECTION_TIMEOUT,
                                )
                                last_connection_time = current_time
                                return plex_server
                            except Exception:
                                continue

                # If we get here, none of the connection attempts worked
                # Fall back to resource.connect() as a last resort
                connected_server: PlexServer | None = account.resource(server_name).connect(
                    timeout=CONNECTION_TIMEOUT
                )
                if connected_server is None:
                    raise ValueError(f"Failed to connect to server '{server_name}'")
                plex_server = connected_server
                last_connection_time = current_time
                return plex_server

            raise ValueError("Insufficient Plex credentials provided")

        except Exception as e:
            if attempt == max_retries - 1:  # Last attempt failed
                raise ValueError(
                    f"Failed to connect to Plex after {max_retries} attempts: {str(e)}"
                ) from e

            # Wait before retrying
            time.sleep(retry_delay)

    # We shouldn't get here but just in case
    raise ValueError("Failed to connect to Plex server")


# Import all tool modules to register their @mcp.tool() decorators
# These imports are intentionally unused - they register tools via side effects
from . import (
    client,  # noqa: F401
    collection,  # noqa: F401
    library,  # noqa: F401
    media,  # noqa: F401
    playlist,  # noqa: F401
    server,  # noqa: F401
    sessions,  # noqa: F401
    user,  # noqa: F401
)
