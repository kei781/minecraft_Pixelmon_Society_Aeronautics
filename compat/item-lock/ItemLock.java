package dev.psa.itemlock;

import com.mojang.brigadier.context.CommandContext;
import com.mojang.logging.LogUtils;
import net.minecraft.ChatFormatting;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.StringTag;
import net.minecraft.nbt.Tag;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.Style;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.enchantment.EnchantmentHelper;
import net.minecraft.world.level.GameRules;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.common.util.FakePlayer;
import net.minecraftforge.event.RegisterCommandsEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.event.entity.item.ItemTossEvent;
import net.minecraftforge.event.entity.living.LivingDropsEvent;
import net.minecraftforge.event.entity.player.PlayerEvent;
import net.minecraftforge.eventbus.api.EventPriority;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;

/** Server-authoritative voluntary drop protection. No new client registry/packet. */
@Mod(ItemLock.ID)
public final class ItemLock {
    public static final String ID = "psa_item_lock";
    public static final String KEY = "psa_item_lock";
    private static final String ESCROW = "psa_item_lock_return";
    private static final String LORE = Component.Serializer.toJson(Component.literal(
            "[잠금] 버리기 방지 · /itemlock 으로 해제")
            .withStyle(Style.EMPTY.withColor(ChatFormatting.GOLD).withItalic(false)));

    public ItemLock() { MinecraftForge.EVENT_BUS.register(this); }

    public static boolean isLocked(ItemStack stack) {
        CompoundTag tag = stack.getTag();
        return !stack.isEmpty() && tag != null && tag.contains(KEY, Tag.TAG_COMPOUND)
                && tag.getCompound(KEY).getBoolean("locked");
    }

    /** Change only our marker/lore. Enchantments, damage, names and other data survive. */
    public static void setLocked(ItemStack stack, boolean locked) {
        if (stack.isEmpty() || isLocked(stack) == locked) return;
        boolean hadTag = stack.getTag() != null;
        CompoundTag root = hadTag ? stack.getTag().copy() : new CompoundTag();
        boolean preserveEmptyTag = hadTag;
        if (locked) {
            if (root.contains(KEY) || (root.contains("display") && !root.contains("display", Tag.TAG_COMPOUND)))
                throw new IllegalArgumentException("기존 아이템 데이터 형식을 유지할 수 없습니다.");
            boolean hadDisplay = root.contains("display", Tag.TAG_COMPOUND);
            CompoundTag display = root.getCompound("display").copy();
            if (display.contains("Lore") && !display.contains("Lore", Tag.TAG_LIST))
                throw new IllegalArgumentException("기존 아이템 설명 형식을 유지할 수 없습니다.");
            if (display.get("Lore") instanceof ListTag rawLore && !rawLore.isEmpty()
                    && rawLore.getElementType() != Tag.TAG_STRING)
                throw new IllegalArgumentException("기존 아이템 설명을 읽을 수 없습니다.");
            ListTag lore = display.getList("Lore", Tag.TAG_STRING).copy();
            CompoundTag marker = new CompoundTag();
            marker.putBoolean("locked", true);
            marker.putBoolean("had_tag", hadTag);
            marker.putBoolean("had_display", hadDisplay);
            marker.putBoolean("had_lore", display.contains("Lore"));
            lore.add(StringTag.valueOf(LORE));
            display.put("Lore", lore);
            root.put("display", display);
            root.put(KEY, marker);
        } else {
            CompoundTag marker = root.getCompound(KEY);
            preserveEmptyTag = marker.contains("had_tag") && marker.getBoolean("had_tag");
            if (root.contains("display", Tag.TAG_COMPOUND)) {
                CompoundTag display = root.getCompound("display").copy();
                if (display.get("Lore") instanceof ListTag rawLore
                        && (rawLore.isEmpty() || rawLore.getElementType() == Tag.TAG_STRING)) {
                    ListTag lore = rawLore.copy();
                    for (int i = lore.size() - 1; i >= 0; i--) {
                        if (LORE.equals(lore.getString(i))) { lore.remove(i); break; }
                    }
                    if (lore.isEmpty() && !marker.getBoolean("had_lore")) display.remove("Lore");
                    else display.put("Lore", lore);
                }
                if (display.isEmpty() && !marker.getBoolean("had_display")) root.remove("display");
                else root.put("display", display);
            }
            root.remove(KEY);
        }
        stack.setTag(root.isEmpty() && !preserveEmptyTag ? null : root);
    }

    public static void denied(ServerPlayer player) {
        // A canceled server action must also undo the vanilla client's prediction.
        if (player.connection != null) player.containerMenu.sendAllDataToRemote();
        player.displayClientMessage(
                Component.literal("잠긴 아이템입니다. /itemlock 으로 해제하세요.")
                        .withStyle(ChatFormatting.GOLD), true);
    }

    /** Keep TrashSlot's separate client preview consistent after refusing a click.
     * Reflection isolates this optional integration: basic Forge needs neither mod.
     */
    public static boolean syncTrashSlot(ServerPlayer player) {
        try {
            Object trash = Class.forName("net.blay09.mods.trashslot.TrashHelper")
                    .getMethod("getTrashItem", Player.class).invoke(null, player);
            Object packet = Class.forName("net.blay09.mods.trashslot.network.MessageTrashSlotContent")
                    .getConstructor(ItemStack.class).newInstance(trash);
            Object networking = Class.forName("net.blay09.mods.balm.api.Balm")
                    .getMethod("getNetworking").invoke(null);
            Class.forName("net.blay09.mods.balm.api.network.BalmNetworking")
                    .getMethod("sendTo", Player.class, Object.class).invoke(networking, player, packet);
            return true;
        } catch (ReflectiveOperationException error) {
            // Protection has already canceled extraction. A sync failure must
            // never fall through into deleting the locked item.
            LogUtils.getLogger().error("Unable to synchronize optional TrashSlot preview", error);
            return false;
        }
    }

    @SubscribeEvent
    public void commands(RegisterCommandsEvent event) {
        event.getDispatcher().register(Commands.literal("itemlock")
                .requires(s -> s.getEntity() instanceof ServerPlayer)
                .executes(c -> toggle(c, false, null))
                .then(Commands.literal("lock").executes(c -> toggle(c, false, true)))
                .then(Commands.literal("unlock").executes(c -> toggle(c, false, false)))
                .then(Commands.literal("offhand").executes(c -> toggle(c, true, null)))
                .then(Commands.literal("status").executes(c -> {
                    ServerPlayer p = c.getSource().getPlayerOrException();
                    c.getSource().sendSuccess(() -> Component.literal(isLocked(p.getMainHandItem())
                            ? "손에 든 아이템: 잠김" : "손에 든 아이템: 잠금 해제"), false);
                    return 1;
                }))
                .then(Commands.literal("recover").executes(c -> {
                    ServerPlayer p = c.getSource().getPlayerOrException();
                    returnStored(p);
                    c.getSource().sendSuccess(() -> Component.literal(
                            "반환 대기 중인 잠긴 아이템: " + stored(p).size() + "묶음. 빈칸이 생기면 자동 반환됩니다."), false);
                    return 1;
                })));
    }

    private static int toggle(CommandContext<CommandSourceStack> context, boolean offhand, Boolean value)
            throws com.mojang.brigadier.exceptions.CommandSyntaxException {
        ServerPlayer player = context.getSource().getPlayerOrException();
        ItemStack stack = offhand ? player.getOffhandItem() : player.getMainHandItem();
        if (stack.isEmpty()) {
            context.getSource().sendFailure(Component.literal("잠글 아이템을 손에 들어 주세요."));
            return 0;
        }
        boolean locked = value == null ? !isLocked(stack) : value;
        try { setLocked(stack, locked); }
        catch (IllegalArgumentException ex) {
            context.getSource().sendFailure(Component.literal(ex.getMessage()));
            return 0;
        }
        player.getInventory().setChanged();
        if (player.connection != null) player.containerMenu.sendAllDataToRemote();
        context.getSource().sendSuccess(() -> Component.literal(locked
                ? "아이템 잠금: 켜짐 — 버리기가 차단됩니다."
                : "아이템 잠금: 해제됨"), false);
        return 1;
    }

    private static CompoundTag persisted(ServerPlayer player) {
        CompoundTag data = player.getPersistentData();
        if (!data.contains(Player.PERSISTED_NBT_TAG, Tag.TAG_COMPOUND))
            data.put(Player.PERSISTED_NBT_TAG, new CompoundTag());
        return data.getCompound(Player.PERSISTED_NBT_TAG);
    }

    public static ListTag stored(ServerPlayer player) {
        CompoundTag data = persisted(player);
        if (!data.contains(ESCROW, Tag.TAG_LIST)) data.put(ESCROW, new ListTag());
        return data.getList(ESCROW, Tag.TAG_COMPOUND);
    }

    /** Safety net for full-inventory GUI close and mod-created toss paths.
     * Forge's toss event is AFTER extraction; cancel alone would delete the item.
     * Persist a copy, then consume the extracted reference to avoid duplicate ownership.
     */
    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public void toss(ItemTossEvent event) {
        if (!(event.getPlayer() instanceof ServerPlayer player)) return;
        // These are lifecycle drops, not a voluntary throw. In particular,
        // removal can run AFTER the final logout save; never escrow then.
        if (player instanceof FakePlayer || player.isDeadOrDying() || player.hasDisconnected()) return;
        ItemStack stack = event.getEntity().getItem();
        if (!isLocked(stack)) return;
        stored(player).add(stack.save(new CompoundTag()));
        stack.setCount(0);
        event.setCanceled(true);
        denied(player);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public void logout(PlayerEvent.PlayerLoggedOutEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player) || player instanceof FakePlayer
                || player.isDeadOrDying()) return;
        // Forge fires logout before PlayerList.save, whereas menu removal is
        // after it. Move both cursors before the final durable player save.
        storeCursor(player, player.inventoryMenu);
        if (player.containerMenu != player.inventoryMenu) storeCursor(player, player.containerMenu);
    }

    private static void storeCursor(ServerPlayer player, AbstractContainerMenu menu) {
        ItemStack stack = menu.getCarried();
        if (!isLocked(stack)) return;
        stored(player).add(stack.save(new CompoundTag()));
        stack.setCount(0);
        menu.setCarried(ItemStack.EMPTY);
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public void deathDrops(LivingDropsEvent event) {
        if (!(event.getEntity() instanceof ServerPlayer player)
                || player.level().getGameRules().getBoolean(GameRules.RULE_KEEPINVENTORY)) return;
        ListTag queue = stored(player);
        for (int q = 0; q < queue.size();) {
            ItemStack stack = ItemStack.of(queue.getCompound(q));
            if (stack.isEmpty()) { q++; continue; }
            if (!EnchantmentHelper.hasVanishingCurse(stack)) event.getDrops().add(new ItemEntity(
                    player.level(), player.getX(), player.getY() + .5, player.getZ(), stack));
            queue.remove(q);
        }
    }

    @SubscribeEvent
    public void tick(TickEvent.PlayerTickEvent event) {
        if (event.phase == TickEvent.Phase.END && event.player instanceof ServerPlayer p
                && p.isAlive() && p.tickCount % 10 == 0) {
            CompoundTag data = p.getPersistentData().getCompound(Player.PERSISTED_NBT_TAG);
            if (data.contains(ESCROW, Tag.TAG_LIST) && !data.getList(ESCROW, Tag.TAG_COMPOUND).isEmpty())
                returnStored(p);
        }
    }

    public static void returnStored(ServerPlayer player) {
        ListTag queue = stored(player);
        Inventory inventory = player.getInventory();
        boolean changed = false;
        for (int q = 0; q < queue.size();) {
            ItemStack remaining = ItemStack.of(queue.getCompound(q));
            // A removed/missing mod can make a saved item unreadable. Keep its
            // original data for recovery after the registry is available again.
            if (remaining.isEmpty()) { q++; continue; }
            // Manual insert avoids Creative-mode Inventory.add silently voiding overflow.
            for (int i = 0; i < 36 && !remaining.isEmpty(); i++) {
                ItemStack existing = inventory.getItem(i);
                int limit = Math.min(inventory.getMaxStackSize(), remaining.getMaxStackSize());
                if (existing.isEmpty()) {
                    inventory.setItem(i, remaining.split(limit));
                    changed = true;
                } else if (ItemStack.isSameItemSameTags(existing, remaining)) {
                    int count = Math.min(remaining.getCount(), Math.max(0, limit - existing.getCount()));
                    if (count > 0) { existing.grow(count); remaining.shrink(count); changed = true; }
                }
            }
            if (remaining.isEmpty()) queue.remove(q);
            else { queue.set(q, remaining.save(new CompoundTag())); q++; }
        }
        if (changed) {
            inventory.setChanged();
            if (player.connection != null) player.containerMenu.sendAllDataToRemote();
        }
    }
}
