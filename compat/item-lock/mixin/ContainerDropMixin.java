package dev.psa.itemlock.mixin;

import dev.psa.itemlock.ItemLock;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.item.ItemStack;
import net.minecraftforge.common.util.FakePlayer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(AbstractContainerMenu.class)
public abstract class ContainerDropMixin {
    @Inject(method = "m_150399_", at = @At("HEAD"), cancellable = true, remap = false)
    private void psa$beforeExtraction(int slot, int button, ClickType type, Player player, CallbackInfo callback) {
        if (!(player instanceof ServerPlayer serverPlayer) || player instanceof FakePlayer) return;
        AbstractContainerMenu menu = (AbstractContainerMenu) (Object) this;
        ItemStack candidate = ItemStack.EMPTY;
        if (type == ClickType.THROW && slot >= 0 && slot < menu.slots.size())
            candidate = menu.getSlot(slot).getItem();
        else if (type == ClickType.PICKUP && slot == -999) candidate = menu.getCarried();
        if (ItemLock.isLocked(candidate)) {
            ItemLock.denied(serverPlayer);
            callback.cancel();
        }
    }
}
