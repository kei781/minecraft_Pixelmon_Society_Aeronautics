# PSA support source deployment on N100

Install the independently reviewed controller as root-owned, mode 0755 at
`/usr/local/libexec/psa-support-autodeploy.py`. With the existing bot still
running, prepare its rollback release.

```sh
sudo /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py bootstrap
```

Install the reviewed service and timer as root-owned, mode 0644 in
`/etc/systemd/system/`. Install the reviewed drop-in at
`/etc/systemd/system/psa-support.service.d/10-autodeploy.conf` with the same
ownership and mode. Load the units and run the first check.

```sh
sudo systemctl daemon-reload
sudo systemctl start psa-support-autodeploy.service
sudo systemctl enable --now psa-support-autodeploy.timer
```

Bootstrap copies local installed Python source and leaves the Git revision
unset. A check can adopt those bytes without a bot restart once it verifies the
exact main revision's successful push workflow, validates the source in the
existing venv, and confirms readiness for the running bot. A different eligible
release restarts only `psa-support.service`.

Inspect the controller's journal and state.

```sh
sudo journalctl --unit=psa-support-autodeploy.service --no-pager -n 30
sudo cat /opt/psa-support/autodeploy/state.json
```

The state records the applied commit, source digest, latest check result, and
any pending switch. A failed activation restores the previous release and
checks its readiness. The next check recovers an interrupted switch before
contacting GitHub. To retry a failed commit after diagnosing it, run the same
controller under the deployment lock.

```sh
sudo /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py run --retry-failed
```

If rollback is still pending, this command retries recovery first. Once
recovery reports that the previous release is healthy, repeat the command to
retry that commit. A terminal GitHub workflow failure can be rerun in GitHub
and is checked again on the regular timer.

Dependency and packaging changes require an operator to coordinate the
existing installation and review updated controller pins when applicable.
Changes to `.github/workflows/python-tests.yml` also require operator review
and an updated controller pin. The controller checks the workflow's source
blob in the exact candidate commit even when GitHub reports a successful run.
Pause the timer and let any active check finish before changing the
installation. Readiness comes from the bot's current systemd invocation,
including its Discord channel and permission check. The release directories
hold source snapshots by digest.
