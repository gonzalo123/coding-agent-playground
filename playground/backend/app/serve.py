"""Entrypoint: bind the API only to the IP of the container's non-sandbox (ingress) network.

The backend joins every `cap-*` network to talk to its worker, so listening on 0.0.0.0 would let
a sandbox reach this API (and its Docker socket) through its own network. Binding to the ingress
IP leaves nothing listening on the `cap-*` addresses.
"""

import os
import socket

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


def swarm_bind_addresses(docker) -> list[str]:
    """Swarm: IPs on `cap-control` (frontend), docker_gwbridge (host-mode published port) and loopback.

    The container is also attached to every `cap-slot-*` network; nothing may listen there.
    The gwbridge address is the one the kernel picks to reach the gwbridge gateway.
    """
    me = docker.containers.get(socket.gethostname())  # swarm sets the hostname to the container id
    control = me.attrs["NetworkSettings"]["Networks"]["cap-control"]["IPAddress"]
    gateway = docker.networks.get("docker_gwbridge").attrs["IPAM"]["Config"][0]["Gateway"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((gateway, 9))  # UDP: no packet is sent
        return [control, probe.getsockname()[0], "127.0.0.1"]  # loopback: the healthcheck


def main() -> None:
    settings = load_settings()
    docker = docker_sdk.from_env()
    port = int(os.environ.get("PORT", "8000"))
    if settings.sandbox_backend == "swarm":
        socks = [socket.create_server((ip, port)) for ip in swarm_bind_addresses(docker)]
        config = uvicorn.Config("app.main:create_app", factory=True)
        uvicorn.Server(config).run(sockets=socks)  # stale services are removed at startup (lifespan)
        return
    _cleanup_all(docker)  # detach stale cap-* networks (e.g. after a container restart) first
    host = ingress_ip(docker, settings)
    uvicorn.run("app.main:create_app", factory=True, host=host, port=port)


if __name__ == "__main__":
    main()
