package dev.psa.pixelmonfps.client;

import com.pixelmonmod.pixelmon.client.ClientProxy;
import com.pixelmonmod.pixelmon.entities.pixelmon.AbstractClientEntity;
import com.pixelmonmod.pixelmon.entities.pixelmon.PixelmonEntity;
import net.minecraftforge.fml.common.Mod;

/** Client-only field/battle visual choice for the pinned Pixelmon 9.2.3 pack. */
@Mod("psapixelmonfieldvisuals")
public final class PixelmonFieldVisuals {
    public PixelmonFieldVisuals() { FieldVisualOptions.register(); }

    /** Keep every original visual in local battles, spectating, or known entity battles. */
    public static boolean battleVisuals(AbstractClientEntity entity) {
        if (!WorldRenderScope.active()) return true;
        if (!(entity instanceof PixelmonEntity pokemon)) return true;
        return pokemon.battleController != null || (ClientProxy.battleManager != null
                && (ClientProxy.battleManager.isBattling() || ClientProxy.battleManager.isSpectating));
    }
}
