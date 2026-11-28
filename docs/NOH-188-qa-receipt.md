# NOH-188 QA receipt

Test target: disposable dedicated Minecraft 1.20.1 / Forge 47.4.20 server with the installed 316-mod pack plus `PSA-Empty-Server-Pause-0.1.0.jar` SHA-256 `38230a39262d9c6778bbf0d4027c743101b7955671093e0ea43012087123bf91`. The QA server used a fresh world and authenticated client joins. No production world or player data was changed.

| Phase | Direct observation |
| --- | --- |
| Empty server boot | Forge reached Done on the identical-byte retry. Server-list ping reported 0 online; console `list` and `time query gametime` responded. |
| First online control | Over 26 seconds, game time 3862→4383 (+521); fueled furnace BurnTime 1103→582 (−521) and CookTime 499→1020 (+521). Status ping 0→1. A hydrated Society carrot grew from age 0→1 at the day boundary in Early Spring with randomTickSpeed 0. |
| First last-player exit | The server logged its one-time save request and pause. Over 56 seconds at 0 online, game time 6297→6297 and furnace BurnTime/CookTime 268/2933→268/2933. A carrot placed at age 0 with day time set to 71999 remained age 0 while empty. Ping and console remained responsive. |
| Rejoin | Authenticated login succeeded. Game time 6297→7351 (+1054); furnace CookTime 2933→3988 (+1055); the carrot advanced age 0→1 when active time crossed the day boundary. A Create millstone at Speed 16 ran while online: Timer 136→111, wheat 64→63, flour output 9. |
| Second last-player exit | Over 83 seconds at 0 online, game time 13043→13043; furnace BurnTime/CookTime 1522/9679 unchanged; Create millstone Speed 16, Timer 315, wheat 61 and flour 27 all unchanged. Status ping and `list` reported 0. |
| Normal stop/restart, still empty | Conditional 0-player `stop` saved and exited normally. After restart, saved game time 13043, furnace 1522/9679, and Create millstone Timer 315/wheat 61/flour 27 were retained at 0 online. |
| Third authenticated join | Game time 13043→14851 (+1808), furnace CookTime 9679→11487 (+1808), Create millstone Timer 315→109, wheat 61→57, flour 27→63 while Speed 16. |
| Final exit and cleanup | The client disconnected normally; ping reported 0 online. Conditional zero-player `stop` saved all dimensions, the QA JVM exited, and its listener closed. The disposable QA server's original properties and mod inventory were restored; the fresh QA world and exported class were retained for audit. |

The crop and machine fixture chunk was loaded with vanilla `/forceload`; this QA does not re-test the FTB map selection path from NOH-187. A player in another dimension and a moving Aeronautics structure were not directly exercised here. The global player count is from Minecraft's single `PlayerList`, and the exact installed Aeronautics JAR drives physics from `ServerLevel.tick`; these are static path findings rather than gameplay observations for those two cases. The Aeronautics Rapier pipeline uses fixed 0.05-second inputs per server tick in inspected bytecode, with no wall-clock catch-up found in that path.

The QA-only exported transformed `MinecraftServer.class` SHA-256 `9bb8e287450c9bbe1651a651575bd23a7de1df82d3ae00f9f525e8dbec637ef3` places the pause handler at bytecode offset 17, its cancellation check at 22 and early return at 28. Forge pre-server tick starts at 33 and KubeJS `postTickServer` at 267, so the real empty path skips both callbacks. The export was used for inspection only; the debug flag is excluded from deployment.

One first attempt to cold boot this exact JAR failed during Farm Life common setup with a fastutil `Object2FloatOpenHashMap.rehash` array-index exception. A retry with byte-identical JAR and the same pack reached Done. This was a real failed attempt, and its cause was not established as the pause module. No pause Mixin application error appeared in that failure.

Build and staging checks: two independent deterministic Java 17 builds produced the same add-on SHA above. The exact installed 316-mod gate patch applied byte-for-byte and passed `bash -n`; a read-only live preflight verified the 316 JAR checksum inventory, three owned baseline files, new add-on hash, and patch applicability. The staging filesystem regression suite passed 10/10, including 316→317→316, interruption recovery, tamper rejection, and cross-process start-lock exclusion. Production staging and restart belong to the separate maintenance operation after final review.
