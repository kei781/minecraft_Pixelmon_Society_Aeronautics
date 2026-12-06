package dev.psa.pixelmonfpsprobe.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import dev.psa.pixelmonfpsprobe.PixelmonFpsProbe;
import net.minecraft.client.Camera;
import net.minecraft.client.renderer.GameRenderer;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.LightTexture;
import org.joml.Matrix4f;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Marks the actual level pass, including Oculus's nested shadow pass. */
@Mixin(value = LevelRenderer.class, remap = false, priority = 1500)
public abstract class WorldPassProbeMixin {
    private static final String RENDER_LEVEL = "m_109599_(Lcom/mojang/blaze3d/vertex/PoseStack;FJZ"
            + "Lnet/minecraft/client/Camera;Lnet/minecraft/client/renderer/GameRenderer;"
            + "Lnet/minecraft/client/renderer/LightTexture;Lorg/joml/Matrix4f;)V";

    @Inject(method = RENDER_LEVEL, at = @At("HEAD"), require = 1, remap = false)
    private void psa$beginWorld(PoseStack pose, float partialTick, long limit, boolean outline,
            Camera camera, GameRenderer gameRenderer, LightTexture light, Matrix4f matrix,
            CallbackInfo info) {
        PixelmonFpsProbe.worldPassBegin();
    }

    @Inject(method = RENDER_LEVEL, at = @At("RETURN"), require = 1, remap = false)
    private void psa$endWorld(PoseStack pose, float partialTick, long limit, boolean outline,
            Camera camera, GameRenderer gameRenderer, LightTexture light, Matrix4f matrix,
            CallbackInfo info) {
        PixelmonFpsProbe.worldPassEnd();
    }
}
