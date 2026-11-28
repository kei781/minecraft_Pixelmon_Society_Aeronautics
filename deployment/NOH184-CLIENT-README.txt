PSA v22 Pixelmon field/battle visuals candidate 0.2.0

This small optional client add-on is for the original PSA Forge Full Experimental v22
Prism instance with Pixelmon 9.2.3, Oculus 1.8.0, and the existing
PSA-Pixelmon-Render-Compat-0.2.0.jar. Keep the existing render compatibility JAR.

Install (with Minecraft fully closed):
1. Open the intended v22 Prism instance folder, then its minecraft/mods folder.
2. Confirm PSA-Pixelmon-Field-Visuals-0.2.0.jar is not already there.
3. Copy the one JAR from this ZIP into that mods folder. Do not replace any file.
4. Launch that instance.

Undo (with Minecraft fully closed):
Remove only PSA-Pixelmon-Field-Visuals-0.2.0.jar from that mods folder and
restart the instance. Leave all original v22 files and settings alone.

The add-on keeps Pixelmon movement and battle logic. Field Pokemon use a still
bind pose without animation calculations or Pokemon ground/Oculus shader shadows.
Animations and both kinds of Pokemon shadow return during a local battle or
spectating; known per-Pokemon battle state also restores them. Pokemon previews
outside the world render pass retain their original animations. It does not
change the server's ambient cry rate; that is a separate server add-on.

This is a candidate: in-world Pokemon appearance, flight/swim bind poses,
battle recovery, shader appearance, and Windows FPS change have not been
validated. Some per-frame Pokemon VBO work remains. Do not assume a particular
FPS improvement.

Operators can use tools/install_pixelmon_field_visuals.py in the source tree for
exact 356-mod v22 hash checks and a recorded install/rollback instead of manual
copying.
