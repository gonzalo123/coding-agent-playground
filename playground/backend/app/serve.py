"""Entrypoint: bind the API only to the IP of the container's non-sandbox (ingress) network.

The backend joins every `cap-*` network to talk to its worker, so listening on 0.0.0.0 would let
a sandbox reach this API (and its Docker socket) through its own network. Binding to the ingress
IP leaves nothing listening on the `cap-*` addresses.
"""

import os

import docker as docker_sdk
import uvicorn

from app.config import Settings, load_settings
from app.sandbox import LABEL, _cleanup_all


def ingress_ip(docker, settings: Settings) -> str:
    """IP of this container on the first network that is not a managed `cap-*` network."""
    attached = docker.containers.get(settings.self_container).attrs["NetworkSettings"]["Networks"]
    for name, info in sorted(attached.items()):
        labels = docker.networks.get(name).attrs.get("Labels") or {}
        if labels.get(LABEL) != "true" and info.get("IPAddress"):
            return info["IPAddress"]
    raise RuntimeError("no ingress network found for the backend container")


def main() -> None:
    settings = load_settings()
    docker = docker_sdk.from_env()
    _cleanup_all(docker)  # detach stale cap-* networks (e.g. after a container restart) first
    host = ingress_ip(docker, settings)
    uvicorn.run("app.main:create_app", factory=True, host=host,
                port=int(os.environ.get("PORT", "8000")))


if __name__ == "__main__":
    main()
