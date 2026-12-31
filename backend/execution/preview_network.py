"""
Preview Network Manager.

Creates and manages a dedicated Docker internal bridge network for Django preview
containers. Key security properties of this network:

  --internal          No routing to the public internet; gateway is suppressed.
                      Containers can only reach other containers on the same network.
  bridge driver       Standard per-host bridge; containers get unique IPs.
  No DNS discovery    We store the container IP in PreviewSession; students
                      cannot guess or enumerate other containers by hostname.

Why NOT testportal_default:
  testportal_default is NOT --internal (has internet access) and carries
  production Redis and PostgreSQL. Preview containers must not reach either.

Why NOT --network none:
  The judge uses none because it needs zero networking. Preview containers
  need the backend to reach them (Stage 4 proxy). none would prevent that.

Why NOT a shared writable bridge:
  A shared bridge would allow student containers to discover and potentially
  attack each other via ARP. We store the IP, not a DNS name, and rely on
  the internal-only flag for outbound isolation.
"""

import logging
import subprocess
from typing import Optional

from .docker_sandbox import get_docker_bin

logger = logging.getLogger(__name__)

PREVIEW_NETWORK_NAME = "examportal_preview_internal"


def _connect_backend_if_needed(docker_bin: str) -> None:
    """Connect running backend container to the preview internal bridge if not already connected."""
    for candidate in ["examportal-staging-backend-1", "backend", "testportal-backend-1"]:
        try:
            subprocess.run(
                [docker_bin, "network", "connect", PREVIEW_NETWORK_NAME, candidate],
                capture_output=True,
                timeout=5,
            )
        except Exception:
            pass


def ensure_preview_network() -> bool:
    """
    Create the examportal_preview_internal bridge network if it does not exist.

    Properties:
      --driver bridge      Standard Linux bridge.
      --internal           Disables the gateway; no outbound internet routing.
      --opt com.docker.network.bridge.enable_icc=true
                           Inter-container communication is allowed (needed for
                           the backend to reach preview containers via IP).
      --opt com.docker.network.bridge.enable_ip_masquerade=false
                           Explicit: no IP masquerade / NAT (belt-and-suspenders).

    Returns True if network exists or was created; False on error.
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        logger.error("Docker not available; cannot ensure preview network.")
        return False

    # Check if already exists
    try:
        result = subprocess.run(
            [docker_bin, "network", "inspect", PREVIEW_NETWORK_NAME],
            capture_output=True,
            timeout=10,
        )
        if result.returncode == 0:
            logger.debug("Preview network '%s' already exists.", PREVIEW_NETWORK_NAME)
            _connect_backend_if_needed(docker_bin)
            return True
    except subprocess.TimeoutExpired:
        logger.warning("Timeout checking preview network existence.")
        return False

    # Create with --internal flag
    try:
        result = subprocess.run(
            [
                docker_bin, "network", "create",
                "--driver", "bridge",
                "--internal",                              # No public internet
                "--opt", "com.docker.network.bridge.enable_icc=true",
                "--opt", "com.docker.network.bridge.enable_ip_masquerade=false",
                "--label", "com.examportal.purpose=preview",
                PREVIEW_NETWORK_NAME,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode == 0:
            logger.info(
                "Created preview network '%s' (internal bridge, no internet).",
                PREVIEW_NETWORK_NAME,
            )
            return True
        else:
            logger.error(
                "Failed to create preview network '%s': %s",
                PREVIEW_NETWORK_NAME,
                result.stderr.strip(),
            )
            return False
    except subprocess.TimeoutExpired:
        logger.error("Timeout creating preview network.")
        return False
    except Exception as exc:
        logger.exception("Exception creating preview network: %s", exc)
        return False


def get_container_ip(container_id: str) -> Optional[str]:
    """
    Inspect a running container and return its IP on the preview internal network.
    Returns None if not found or not on the network.
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        return None
    try:
        result = subprocess.run(
            [
                docker_bin, "inspect",
                "--format",
                f"{{{{.NetworkSettings.Networks.{PREVIEW_NETWORK_NAME}.IPAddress}}}}",
                container_id,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        ip = result.stdout.strip()
        return ip if ip and ip != "<no value>" else None
    except Exception as exc:
        logger.warning("Could not get container IP for %s: %s", container_id[:12], exc)
        return None


def remove_preview_network_if_empty() -> None:
    """
    Attempt to remove the preview network if no containers are attached.
    Called during full system cleanup (e.g. tests). Safe to ignore failures.
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        return
    try:
        subprocess.run(
            [docker_bin, "network", "rm", PREVIEW_NETWORK_NAME],
            capture_output=True,
            timeout=10,
        )
    except Exception:
        pass
