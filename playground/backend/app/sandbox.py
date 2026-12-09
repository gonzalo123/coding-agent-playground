"""Sandbox provisioning with the Docker Engine API (SANDBOX_BACKEND=container)."""

import asyncio
import logging

from docker.errors import NotFound

from app.config import Settings

log = logging.getLogger(__name__)

LABEL = "com.coding-agent-playground.managed"
LABEL_WORKSPACE = "com.coding-agent-playground.workspace-id"


def sandbox_name(preview_port: int) -> str:
    return f"sandbox-{preview_port}"


def worker_url(preview_port: int) -> str:
    return f"http://{sandbox_name(preview_port)}:9000"


def _labels(workspace_id: str) -> dict[str, str]:
    return {LABEL: "true", LABEL_WORKSPACE: workspace_id}


def _sandbox_env(workspace, settings: Settings) -> dict[str, str]:
    # Allowlist: no other manager variable reaches the sandbox.
    return {
        "WORKSPACE_ID": workspace.id,
        "PREVIEW_PUBLIC_PORT": str(workspace.preview_port),
        "PREVIEW_ALLOWED_HOSTS": settings.preview_public_host,
        "WORKER_TOKEN": workspace.worker_token,
        **settings.credentials,
    }


def _disconnect(network, names: list[str]) -> None:
    network.reload()
    connected = {c.name for c in network.containers}
    for name in names:
        if name in connected:
            network.disconnect(name, force=True)


def _start(workspace, settings: Settings, docker) -> str:
    peers = [settings.self_container, settings.gateway_container]
    network = None
    try:
        network = docker.networks.create(
            workspace.network_name, driver="bridge", labels=_labels(workspace.id))
        for peer in peers:
            network.connect(peer)
        container = docker.containers.run(
            settings.sandbox_image,
            name=sandbox_name(workspace.preview_port),
            detach=True,
            network=workspace.network_name,
            environment=_sandbox_env(workspace, settings),
            labels=_labels(workspace.id),
            privileged=False,
            cap_drop=["ALL"],
            security_opt=["no-new-privileges:true"],
            mem_limit="2g",
            memswap_limit="2g",
            nano_cpus=2_000_000_000,
            pids_limit=512,
        )
        return container.id
    except Exception:
        try:
            _stop(workspace, settings, docker)
        except Exception:
            log.exception("rollback of %s failed", workspace.id)
        raise


def _stop(workspace, settings: Settings, docker) -> None:
    errors: list[str] = []

    def step(fn):
        try:
            fn()
        except NotFound:
            pass
        except Exception as e:  # noqa: BLE001 - collected and raised at the end
            errors.append(f"{type(e).__name__}: {e}")

    def remove_container():
        container = docker.containers.get(sandbox_name(workspace.preview_port))
        try:
            container.stop(timeout=10)
        finally:
            container.remove(force=True)

    def remove_network():
        network = docker.networks.get(workspace.network_name)
        _disconnect(network, [settings.self_container, settings.gateway_container])
        network.remove()

    step(remove_container)
    step(remove_network)
    if errors:
        raise RuntimeError("; ".join(errors))


def _cleanup_all(docker) -> None:
    errors: list[str] = []
    flt = {"label": f"{LABEL}=true"}
    for container in docker.containers.list(all=True, filters=flt):
        try:
            container.remove(force=True)
        except NotFound:
            pass
        except Exception as e:  # noqa: BLE001
            errors.append(f"{type(e).__name__}: {e}")
    for network in docker.networks.list(filters=flt):
        try:
            network.reload()
            for c in network.containers:
                network.disconnect(c.name, force=True)
            network.remove()
        except NotFound:
            pass
        except Exception as e:  # noqa: BLE001
            errors.append(f"{type(e).__name__}: {e}")
    if errors:
        raise RuntimeError("; ".join(errors))


async def start_sandbox(workspace, settings: Settings, docker) -> str:
    return await asyncio.to_thread(_start, workspace, settings, docker)


async def stop_sandbox(workspace, settings: Settings, docker) -> None:
    await asyncio.to_thread(_stop, workspace, settings, docker)


async def cleanup_all(docker, settings: Settings) -> None:
    await asyncio.to_thread(_cleanup_all, docker)
