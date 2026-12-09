"""Sandbox provisioning with the Docker Engine API (SANDBOX_BACKEND=container or swarm)."""

import asyncio
import logging
import time

from docker.errors import NotFound

from app.config import Settings

log = logging.getLogger(__name__)

LABEL = "com.coding-agent-playground.managed"
LABEL_WORKSPACE = "com.coding-agent-playground.workspace-id"

# Controls the swarm branch applies; each one is "supported" in playground/SWARM.md (Verified
# capabilities). Anything not listed there is not applied and not claimed.
SWARM_CONTROLS = ("cap_drop", "no_new_privileges", "pids_limit")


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


def _start_service(workspace, settings: Settings, docker) -> str:
    name = sandbox_name(workspace.preview_port)
    container_spec = {
        "Image": settings.sandbox_image,
        "Env": [f"{k}={v}" for k, v in _sandbox_env(workspace, settings).items()],
        "CapabilityDrop": ["ALL"],
        "Privileges": {"NoNewPrivileges": True},
    }
    task_template = {
        "ContainerSpec": container_spec,
        "Resources": {"Limits": {"MemoryBytes": 2 * 1024**3, "NanoCPUs": 2_000_000_000,
                                 "Pids": 512}},
        "RestartPolicy": {"Condition": "none"},
        "Placement": {"Constraints": list(settings.sandbox_placement)},
        "Networks": [{"Target": f"cap-slot-{workspace.preview_port}"}],
    }
    service_id = docker.api.create_service(
        task_template, name=name, labels=_labels(workspace.id))["ID"]
    try:
        _wait_for_task(docker.services.get(service_id), settings.swarm_start_timeout_seconds)
        return service_id
    except Exception:
        try:
            docker.services.get(service_id).remove()
        except Exception:
            log.exception("rollback of %s failed", workspace.id)
        raise


def _wait_for_task(service, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        for task in service.tasks():
            status = task.get("Status", {})
            state = status.get("State")
            if state == "running":
                return
            if state in ("failed", "rejected"):
                raise RuntimeError(f"Sandbox task {state}: {status.get('Err') or 'no detail'}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError("Sandbox service did not start in time")
        time.sleep(min(1.0, remaining))


def _stop_service(workspace, docker) -> None:
    try:
        docker.services.get(sandbox_name(workspace.preview_port)).remove()
    except NotFound:
        pass


def _cleanup_services(docker) -> None:
    errors: list[str] = []
    for service in docker.services.list(filters={"label": f"{LABEL}=true"}):
        try:
            service.remove()
        except NotFound:
            pass
        except Exception as e:  # noqa: BLE001
            errors.append(f"{type(e).__name__}: {e}")
    if errors:
        raise RuntimeError("; ".join(errors))


def _service_running(workspace, docker) -> bool:
    try:
        service = docker.services.get(sandbox_name(workspace.preview_port))
    except NotFound:
        return False
    return any(t.get("Status", {}).get("State") == "running" for t in service.tasks())


def _container_running(workspace, docker) -> bool:
    try:
        c = docker.containers.get(sandbox_name(workspace.preview_port))
    except NotFound:
        return False
    c.reload()
    return c.status == "running"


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
    fn = _start_service if settings.sandbox_backend == "swarm" else _start
    return await asyncio.to_thread(fn, workspace, settings, docker)


async def stop_sandbox(workspace, settings: Settings, docker) -> None:
    if settings.sandbox_backend == "swarm":
        await asyncio.to_thread(_stop_service, workspace, docker)
    else:
        await asyncio.to_thread(_stop, workspace, settings, docker)


async def cleanup_all(docker, settings: Settings) -> None:
    fn = _cleanup_services if settings.sandbox_backend == "swarm" else _cleanup_all
    await asyncio.to_thread(fn, docker)


async def is_sandbox_running(workspace, settings: Settings, docker) -> bool:
    fn = _service_running if settings.sandbox_backend == "swarm" else _container_running
    return await asyncio.to_thread(fn, workspace, docker)
