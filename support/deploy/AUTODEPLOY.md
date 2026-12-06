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

After enabling autodeploy, use the managed operator commands. They run as
`psa-support` with `/etc/psa-support.json` and hold a shared deployment lock
until the command finishes. They validate the immutable release selected by
the root-owned `current` pointer. If the bot is running, its invocation must
match that release, including a pre-autodeploy bot whose installed bytes match
the bootstrap release. If the bot is stopped or waiting to restart, commands use
the same validated release the bot will use on its next start. Retry after any
deployment finishes or the running invocation matches the pointer. The original
venv launcher is for installations without autodeploy.

```sh
sudo systemd-run --wait --pipe --collect --uid=psa-support --gid=psa-support \
  --property=WorkingDirectory=/opt/psa-support --property=EnvironmentFile=/etc/psa-support.env \
  /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator check
sudo -u psa-support /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator tickets
sudo -u psa-support /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator update 1 \
  --status needs_information --result-file /var/lib/psa-support/result.json
```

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
installation. The controller, deploy service, timer, and bot drop-in must
match the regular root-owned installed files byte for byte before that
candidate can be deployed or adopted. The candidate's `psa-support.service.d`
must contain exactly `10-autodeploy.conf`. For a control upgrade, stop
`psa-support-autodeploy.timer` and wait for the deploy service and any operator
commands to finish. Install the four independently reviewed artifacts from
the exact candidate commit at the paths above, then run
`sudo systemctl daemon-reload`. If the bot drop-in's launch command changed,
restart only `psa-support.service` and confirm its Discord readiness. Run the
explicit retry command above and start the timer again after the check.

Readiness comes from the bot's current systemd invocation, including its
Discord channel and permission check. Release directories hold source
snapshots by digest.
