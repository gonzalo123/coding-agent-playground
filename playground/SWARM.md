# Playground on Docker Swarm

`SANDBOX_BACKEND=swarm` makes the backend create each sandbox as a one-replica Swarm service, and
`stack.yml` deploys the backend, the preview gateway and the frontend with `docker stack deploy`.
`docker compose up` (see `README.md`) remains the main way to run the Playground locally.

> **WARNING (accepted PoC limitation).** There is NO authentication on the API or the UI, and no
> isolation from the host is claimed. Deploy only on an internal network behind a firewall/VPN.

## Verified capabilities

Checked on Docker Engine 29.10.1 (API 1.57, Docker Desktop, single-node Swarm) with the Python
`docker` 7.2.0 package (`uv.lock`). The high-level `services.create` has `cap_drop` but no
`no-new-privileges` and no PIDs limit, so the manager uses the public low-level
`client.api.create_service` with a `TaskTemplate` dict. Only rows marked "supported" are applied.

| Capability | Result | Evidence |
| --- | --- | --- |
| Engine / API | 29.10.1 / 1.57 | `docker version` |
| `cap_drop=["ALL"]` (`ContainerSpec.CapabilityDrop`) | supported | `docker inspect <task container>`: `CapDrop=[ALL]`, `CapEff: 0000000000000000` |
| `no-new-privileges` (`ContainerSpec.Privileges.NoNewPrivileges`) | supported | `SecurityOpt=[no-new-privileges=true]`, `NoNewPrivs: 1` in `/proc/self/status` |
| PIDs limit (`Resources.Limits.Pids`) | supported | `PidsLimit=512` |
| Memory 2 GiB / 2 CPUs | supported | `Memory=2147483648`, `NanoCpus=2000000000` |
| Swap limit (`memswap_limit`) | unsupported | services have no such field; the task container showed `MemorySwap=4294967296` (2 GiB of swap allowed) |
| Non-root user inherited from the image | supported | `docker inspect`: `User=sandbox`; `id` gives uid 10001 |
| No mounts, no published ports | supported | `Mounts=[]`; `docker service inspect` has no published ports |
| DNS `sandbox-<port>` from the gateway with `proxy_pass` by variable | supported | previews 8101/8102 return 200 through the gateway |
| WebSocket (`vite-hmr`) through the gateway | supported | handshake returns `101` (integration test) |
| Host-mode ports (`mode: host`) | supported | `curl 127.0.0.1:8000/api/health`, `:8101` and the frontend port work. The port is forwarded to the container's `docker_gwbridge` address, so services must listen there |
| Image only present locally, one-node Swarm | supported | service created and running from a locally built tag. `docker stack deploy` warns that nodes could run different image versions; on multi-node clusters use a registry |
| Registry image without auth | supported only as designed | unreachable image: task `rejected` with the engine's error, reported by the manager and the service removed |
| Private registry with credentials | not verified | no private registry available; not supported by this spec (`--with-registry-auth` covers only stack services) |
| Isolation between sandboxes (separate overlay `cap-slot-<port>`) | supported on this node | from sandbox 8101: `getent hosts sandbox-8102` empty; task IP of 8102 ports 9000/5173 time out |
| Sandbox cannot reach backend/gateway ports via `playground-backend` / `preview-gateway` names | supported | connections to their `cap-slot-*` addresses refused: the backend binds only `cap-control`, `docker_gwbridge` and loopback (`app/serve.py`); the gateway only its `docker_gwbridge` address (`15-listen-ip.sh`) |
| Sandbox cannot reach host-published ports | **unsupported** | on Docker Desktop, `host.docker.internal:8000` and `:8101-8105` are reachable from a sandbox (same accepted limitation as the compose mode). Not tested on a Linux host or multi-node cluster |
| Egress restriction | unsupported | the sandbox needs Internet |

## Requirements

- Docker Engine with Swarm active and a manager node (`docker info --format '{{.Swarm.LocalNodeState}}'` is `active`).
- Images the nodes can pull **without authentication** (an internal read-only registry); private registries with credentials are not supported for `SANDBOX_IMAGE`.
- The three services are pinned to the manager, so `PREVIEW_PUBLIC_HOST` is that node's name or IP.

## Deploy

```sh
docker swarm init                      # only if you have no Swarm yet
docker build -f sandbox/Dockerfile -t registry.example.com/playground-sandbox:<tag> .
docker build -f playground/backend/Dockerfile -t registry.example.com/playground-backend:<tag> .
docker build -t registry.example.com/playground-frontend:<tag> playground/frontend
docker push ...   # the three images; for mixed clusters use `docker buildx build --platform linux/amd64,linux/arm64 --push`
cp stack.env.example stack.env         # fill in images, PREVIEW_PUBLIC_HOST, GWBRIDGE_SUBNET, credentials
set -a; . ./stack.env; set +a; docker stack deploy -c stack.yml --with-registry-auth cap
docker stack services cap              # wait for 1/1 (the frontend may restart once until the backend exists)
```

Open `http://<PREVIEW_PUBLIC_HOST>:<FRONTEND_PORT>`. `GWBRIDGE_SUBNET` comes from
`docker network inspect docker_gwbridge --format '{{(index .IPAM.Config 0).Subnet}}'`.
Behind TLS interception, pass `--secret id=extra_ca,src=ca.pem` to the sandbox and frontend builds.
Placement of sandboxes: `SANDBOX_PLACEMENT=node.labels.sandbox==true` (comma-separated, each with `==` or `!=`).

Design: `stack.yml` creates five fixed overlay networks `cap-slot-8101..8105` to which the backend and
the gateway are permanently attached (attaching networks to the backend at run time would restart
it and lose the in-memory state). Sandbox N joins only `cap-slot-N`.

## Cleanup

```sh
docker stack rm cap
docker service ls --filter label=com.coding-agent-playground.managed=true -q | xargs -r docker service rm
docker network ls --filter name=cap-          # wait until none remain
docker swarm leave --force                    # ONLY if you initialised the Swarm just for this test
```

## Security and limitations

- Mounting the Docker socket in the backend on a manager node gives control of the whole cluster to anyone who compromises that container or reaches its API. Worse than local.
- No authentication: anyone with network access to the backend or frontend port can create workspaces and run an agent with the provider credentials. Use an internal network, firewall or VPN.
- Sandbox environment variables (including provider credentials and the worker token) are visible with `docker service inspect` to anyone with manager access. Evolution: Docker secrets or an inference proxy.
- Sandbox egress is unrestricted. Sandboxes share nodes with other workloads unless `SANDBOX_PLACEMENT` is set.
- Published ports in host mode listen on all interfaces of the manager (no `127.0.0.1` equivalent).
- Single backend replica, `update_config: order: stop-first`. Isolation controls depend on the Docker version; only those in the table are applied.
