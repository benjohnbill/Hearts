# AWS test deployment

Two Amazon Linux 2023 hosts from the `HeartsDeployment` stack in `ap-northeast-2`. This directory creates no AWS resource.

| Host | Containers | Listens on |
|---|---|---|
| Server A | PostgreSQL, API, H10 publisher, web (Caddy) | PostgreSQL on the private IP (5432), web on loopback (8080) |
| Server B | execution worker | nothing |

The security group must admit 5432 on Server A from Server B only. Nothing is public. Use Session Manager port forwarding for the web.

## Deploy

Run as root on each host, from a checkout of the pinned commit. `deploy.sh` fetches the release by full SHA.

```bash
bash deploy/aws/host-setup.sh                                                     # both hosts
HEARTS_CONTROL_IP=<A private IP> bash deploy/aws/deploy.sh worker <SHA> --check   # B: the first run fails until A is up
HEARTS_PRIVATE_IP=<A private IP> bash deploy/aws/deploy.sh control <SHA> --check  # A
```

On the first run, copy `/etc/hearts/worker.verifier` from B to the same path on A before deploying A, then rerun B. It is a SCRAM verifier, not the password. Restrict it all the same.

`--check` adds synthetic sessions and a synthetic handler. Without it, the current product registers no session policy, so every `/v1` request is refused and the worker has nothing to run.

## Verify

```bash
python3 deploy/aws/check/verify.py basic                 # A
python3 deploy/aws/check/verify.py seed check-a slow-1   # A
docker kill hearts-worker-1                              # B, while slow-1 runs; then docker start hearts-worker-1
python3 deploy/aws/check/verify.py wait slow-1 3         # A: recovered under a new assignment
python3 deploy/aws/check/verify.py persist slow-1        # A, also after a reboot
```

## Roll back

`deploy.sh rollback control|worker` starts the previous release. A failed deployment tries to restore the running release. Migrations only move forward, so a rollback keeps the newer schema. `/opt/hearts/backups` keeps the last five dumps, one from before each deployment.

## Not covered

Product Stop (K06), account grants (K04), private S3 use and the Android client are not in the deployed revision.
