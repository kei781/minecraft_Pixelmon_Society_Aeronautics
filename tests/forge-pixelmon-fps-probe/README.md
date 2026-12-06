# Disposable Pixelmon visual probe

Install this test JAR only in an isolated client. Before launch, create the
client game directory marker `.psa-disposable-qa` and add both JVM properties:
`-Dpsa.pixelmonFpsProbe=true` and
`-Dpsa.pixelmonFpsProbe.functional=true`. The first world 30 seconds are warmup;
the functional observation window then lasts at most 600 seconds. A JSON
checkpoint is atomically replaced every 10 seconds under `psa-validation/`.
Disconnecting early records `interrupted`, not a completed run.

In one authenticated world session, use the add-on's **Mods → Config** screen
to visit OFF/OFF, ON/OFF, OFF/ON, and ON/ON. Return to the world after each
change so real Pixelmon world renders occur; then enter and leave a local battle
or spectating state. The `option_segments` entries contain the two live getter
values, start/end times, config file hashes, shader state, and actual field and
battle main/shadow render counters. A state with zero field render observations
does not prove its animation or shadow behavior. `phase_transitions` and battle
pass counters must both be inspected for battle restoration.
For persistence, restart the isolated client once after saving the desired
final state. Compare the next run's `initial_live_option_state` and
`field_config_sha256_at_world_start` with the prior saved state/hash. One run
can cover all four hot settings; this single restart checks disk reload.

The probe never changes options or entities. Its optional reflection allows a
baseline run without the field-visual add-on. Functional mode disables the FPS
percentiles because changing options within one run makes them incomparable.
For a separate 60-second, single-state FPS sample, omit the `functional`
property and use otherwise identical client conditions. Neither probe JAR nor
its marker belongs in the player pack.
