# Empty-server simulation pause (NOH-188)

## Behavior

The dedicated server runs normal Minecraft, Forge, and mod gameplay ticks while at least one player is online in any dimension. On the first tick after the last player disconnects, it requests a normal world save and pauses gameplay ticks. World time, scheduled and random block ticks, block entities, entities, Forge server/level tick listeners, and the installed Aeronautics physics path stop advancing. The outer 50 ms server loop continues to service login, network connections, queued server tasks, console commands, and shutdown. Joining again resumes normal ticks without replaying the elapsed wall-clock time.

The existing FTB selected growth regions still determine which farm chunks stay loaded while the server runs. They continue to receive game ticks whenever any player is online. Pausing applies to all dimensions when the total online count is zero, including selected regions.

This is a dedicated-server-only add-on. Clients do not install it. The last-player save uses Minecraft's flush path to write recently dirty chunks before normal chunk saving stops. Its boolean return indicates that at least one level was iterated, not proof that every storage device durably committed data. Save exceptions are not suppressed. The server's native status and Forge's cached status JSON are refreshed during the pause so server-list pings show the current online count.

## Build and stage

`tools/build_empty_pause.py` pins the exact Minecraft 1.20.1 SRG server JAR and Forge 47.4.20 universal JAR by SHA-256, compiles with Java 17, and makes a deterministic add-on JAR. Run it twice to separate fresh output paths and compare SHA-256 before use.

`tools/stage_empty_pause.py --preflight JAR --server-root ROOT` reads and verifies the baseline's 316 JAR hashes, owned profile/control files, and exact add-on without changing or stopping the server. `--apply JAR` requires the server to be stopped, holds its start lock through the transaction, backs up only the three changed gate files, and installs the JAR with an exact 317-JAR start gate. `--rollback` holds the same lock, requires a stopped server, and restores those files plus removes only this add-on; it never rewinds the world. Normal operator maintenance separately takes a stopped full-world backup before staging. Do not run `--apply` until runtime QA and independent review are complete.

## Verification gates

- Real dedicated server with the installed 316-mod baseline plus this add-on, fresh disposable world, authenticated client join and reconnect.
- At zero online, console `list` and read-only `time query gametime` respond; server-list ping reports zero; the login path remains responsive.
- Across 1 → 0 → 1 → 0 players, game time and a fueled furnace's burn/cook counters advance only with a player online. A correctly watered Dew daily crop can test scheduled growth at the day boundary; tagged crops do not use ordinary random ticks in this pack.
- Repeated pause/resume, normal stop/restart at zero players, and save/restore of the disposable world's fixture state.
- Exact installed Aeronautics JAR and Forge patch paths are checked alongside the game observations. Representative tests do not prove every third-party mod has no independent wall-clock worker; any such discovered worker requires a scoped follow-up.

Record actual observations in the QA receipt after they occur. Until then, the candidate remains unapproved for deployment.
