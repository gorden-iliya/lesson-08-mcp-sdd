"""Environment configuration: every value comes from .env, nothing is defaulted."""
import os
from urllib.parse import urlparse

import boto3
from dotenv import find_dotenv, load_dotenv

# AWS credentials are not listed: boto3 resolves them from ~/.aws (AWS_PROFILE picks a
# profile) or from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, and we only check one is found.
REQUIRED = (
    "AWS_REGION",
    "BEDROCK_MODEL_ID",
    "BEDROCK_EMBEDDING_MODEL_ID",
    "MCP_SERVER_URL",
)


def load_settings() -> dict[str, str]:
    """Load .env and return the required settings, or stop naming every missing one."""
    load_dotenv(find_dotenv())
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        raise SystemExit(
            f"Missing required environment variable(s): {', '.join(missing)}. "
            "Set them in .env and run again."
        )
    if not aws_credentials_found():
        raise SystemExit(
            "No AWS credentials found. Configure a profile in ~/.aws and set AWS_PROFILE in .env "
            "if it isn't the default one."
        )
    return {name: os.environ[name] for name in REQUIRED}


def aws_credentials_found() -> bool:
    return boto3.Session().get_credentials() is not None


def server_address(url: str) -> tuple[str, int, str]:
    """Split MCP_SERVER_URL into (host, port, path) so the server binds where clients connect."""
    parsed = urlparse(url)
    if not parsed.hostname or not parsed.port:
        raise SystemExit(f"MCP_SERVER_URL must include a host and port, got: {url}")
    return parsed.hostname, parsed.port, parsed.path or "/mcp"
