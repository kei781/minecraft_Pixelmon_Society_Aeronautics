package dev.psa.itemlocktest;

import com.google.gson.GsonBuilder;
import com.mojang.authlib.GameProfile;
import dev.psa.itemlock.ItemLock;
import io.netty.channel.embedded.EmbeddedChannel;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.StringTag;
import net.minecraft.network.Connection;
import net.minecraft.network.ConnectionProtocol;
import net.minecraft.network.protocol.PacketFlow;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import net.minecraft.world.SimpleContainer;
import net.minecraft.world.entity.item.ItemEntity;
import net.minecraft.world.inventory.ChestMenu;
import net.minecraft.world.inventory.ClickType;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.Enchantments;
import net.minecraft.world.level.GameRules;
import net.minecraft.world.level.Level;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.AABB;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.common.util.FakePlayer;
import net.minecraftforge.common.util.FakePlayerFactory;
import net.minecraftforge.event.server.ServerStartedEvent;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.eventbus.api.SubscribeEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.ModList;

/** Actual transformed Forge player/menu calls in an isolated, opt-in dedicated server. */
@Mod("psa_item_lock_test")
public final class ItemLockProbe {
    private final Map<String,Object> results = new LinkedHashMap<>();
    private ServerLevel level;
    private ServerPlayer player;
    private MinecraftServer activeServer;
    private Runnable deferred;
    private int ticksUntilCheck;
    private int chunkWaits;
    private final List<EmbeddedChannel> lifecycleChannels = new ArrayList<>();
    private final AABB area = new AABB(-32,0,-32,32,256,32);
    public ItemLockProbe() { MinecraftForge.EVENT_BUS.register(this); }
    private static void check(boolean condition,String message) {
        if (!condition) throw new AssertionError(message);
    }
    private void test(String name,Runnable action) {
        action.run(); results.put(name,"PASS");
    }
    private int worldItems() { return level.getEntitiesOfClass(ItemEntity.class,area).size(); }
    private int worldQuantity() { return level.getEntitiesOfClass(ItemEntity.class,area).stream()
            .mapToInt(e -> e.getItem().getCount()).sum(); }
    private void later(Runnable action) {
        check(deferred==null,"overlapping native checks");deferred=action;ticksUntilCheck=2;
    }
    private void reset() {
        for (ItemEntity entity:level.getEntitiesOfClass(ItemEntity.class,area)) entity.discard();
        player.getInventory().clearContent();
        player.containerMenu=player.inventoryMenu;
        player.containerMenu.setCarried(ItemStack.EMPTY);
        player.getInventory().selected=0;
        ItemLock.stored(player).clear();
    }
    private static ItemStack locked(int count) {
        ItemStack stack=new ItemStack(Items.COBBLESTONE,count);
        ItemLock.setLocked(stack,true); return stack;
    }
    private int menuSlot(int inventoryIndex) {
        for (int i=0;i<player.containerMenu.slots.size();i++) {
            Slot slot=player.containerMenu.getSlot(i);
            if (slot.container==player.getInventory() && slot.getContainerSlot()==inventoryIndex) return i;
        }
        throw new AssertionError("Inventory slot not found");
    }

    @SubscribeEvent
    public void started(ServerStartedEvent event) {
        if (!Boolean.getBoolean("psa.itemlock.test")) return;
        MinecraftServer server=event.getServer();
        if (!server.isDedicatedServer() || server.getPlayerCount()!=0)
            throw new IllegalStateException("Isolated zero-player dedicated test server required");
        activeServer=server;
        server.execute(() -> {
            try {
                level=server.overworld();
                player=lifecyclePlayer(server);
                player.setPos(.5,80,.5);
                // A FakePlayer supplies no normal player chunk ticket. Some pack
                // optimizations unload spawn chunks with zero real players.
                level.setChunkForced(0,0,true);
                level.getChunk(0,0);
                results.put("probe_chunk_forced",true);
                later(() -> waitForChunk(server));
                if (deferred==null) finish(true,null);
            } catch (Throwable failure) {
                finish(false,failure);
            }
        });
    }

    private void waitForChunk(MinecraftServer server) {
        boolean loaded=level.areEntitiesLoaded(0L);
        boolean ticking=level.isPositionEntityTicking(player.blockPosition());
        results.put("probe_chunk_state",Map.of("entities_loaded",loaded,"entity_ticking",ticking,
                "checks",++chunkWaits));
        check(chunkWaits<=100,"test chunk never became entity ticking");
        if(!loaded || !ticking) { later(() -> waitForChunk(server));return; }
        run(server);
    }

    @SubscribeEvent
    public void tick(TickEvent.ServerTickEvent event) {
        if (event.phase!=TickEvent.Phase.END || deferred==null || --ticksUntilCheck>0) return;
        Runnable action=deferred;deferred=null;
        try { action.run();if(deferred==null) finish(true,null); }
        catch (Throwable failure) { finish(false,failure); }
    }

    private void finish(boolean ok,Throwable failure) {
        deferred=null;
        if(failure!=null) { results.put("failure",failure.toString());failure.printStackTrace(); }
        results.put("success",ok);
        try {
            Files.writeString(Path.of(System.getProperty("psa.itemlock.report","item-lock-test.json")),
                    new GsonBuilder().setPrettyPrinting().create().toJson(results));
        } catch(Exception ex) { throw new RuntimeException(ex); }
        finally {
            for(EmbeddedChannel channel:lifecycleChannels) channel.finishAndReleaseAll();
            if(level!=null) level.setChunkForced(0,0,false);activeServer.halt(false);
        }
    }

    private void run(MinecraftServer server) {
        test("original_enchants_damage_lore_roundtrip",() -> {
            ItemStack tool=new ItemStack(Items.DIAMOND_SHOVEL);
            CompoundTag tag=tool.getOrCreateTag();tag.putInt("Damage",133);tag.putInt("RepairCost",1);
            ListTag enchant=new ListTag();
            for (String id:new String[]{"efficiency","unbreaking","fortune","mending"}) {
                CompoundTag e=new CompoundTag();e.putString("id","minecraft:"+id);
                e.putShort("lvl",(short)((id.equals("efficiency")||id.equals("unbreaking"))?4:1));enchant.add(e);
            }
            tag.put("Enchantments",enchant);
            CompoundTag display=new CompoundTag();ListTag lore=new ListTag();
            lore.add(StringTag.valueOf("{\"text\":\"original\"}"));display.put("Lore",lore);tag.put("display",display);
            CompoundTag before=tool.save(new CompoundTag());
            ItemLock.setLocked(tool,true);check(ItemLock.isLocked(tool),"not locked");
            ItemLock.setLocked(tool,false);check(before.equals(tool.save(new CompoundTag())),"tool data changed");
        });
        test("empty_tag_roundtrip",() -> {
            ItemStack stack=new ItemStack(Items.STONE,64);CompoundTag before=stack.save(new CompoundTag());
            ItemLock.setLocked(stack,true);ItemLock.setLocked(stack,false);
            check(before.equals(stack.save(new CompoundTag())),"created leftover display/tag");
        });
        test("explicit_empty_nbt_roundtrip",() -> {
            ItemStack stack=new ItemStack(Items.STONE);stack.setTag(new CompoundTag());
            ItemLock.setLocked(stack,true);ItemLock.setLocked(stack,false);
            check(stack.getTag()!=null && stack.getTag().isEmpty(),"explicit empty NBT was removed");
        });
        test("malformed_lore_refused_without_mutation",() -> {
            ItemStack stack=new ItemStack(Items.STONE);ListTag lore=new ListTag();lore.add(new CompoundTag());
            stack.getOrCreateTagElement("display").put("Lore",lore);CompoundTag before=stack.save(new CompoundTag());
            boolean refused=false;try { ItemLock.setLocked(stack,true); } catch (IllegalArgumentException ex) {refused=true;}
            check(refused && before.equals(stack.save(new CompoundTag())),"malformed lore overwritten");
        });
        for (boolean whole:new boolean[]{false,true}) test("world_"+(whole?"ctrl_q":"q"),() -> {
            reset();player.getInventory().setItem(0,locked(64));
            check(!player.drop(whole),"locked drop allowed");
            check(player.getMainHandItem().getCount()==64 && worldItems()==0 && ItemLock.stored(player).isEmpty(),"item moved/lost");
        });
        for (int button:new int[]{0,1}) test("inventory_throw_"+button,() -> {
            reset();player.getInventory().setItem(10,locked(64));
            player.containerMenu.clicked(menuSlot(10),button,ClickType.THROW,player);
            check(player.getInventory().getItem(10).getCount()==64 && worldItems()==0,"GUI throw allowed");
        });
        for (int button:new int[]{0,1}) test("cursor_outside_"+button,() -> {
            reset();player.containerMenu.setCarried(locked(64));
            player.containerMenu.clicked(-999,button,ClickType.PICKUP,player);
            check(player.containerMenu.getCarried().getCount()==64 && worldItems()==0,"cursor item lost");
        });
        test("lock_follows_normal_slot_move",() -> {
            reset();player.getInventory().setItem(0,locked(8));
            player.containerMenu.clicked(menuSlot(0),0,ClickType.PICKUP,player);
            player.containerMenu.clicked(menuSlot(10),0,ClickType.PICKUP,player);
            check(ItemLock.isLocked(player.getInventory().getItem(10)),"lock did not move");
            player.containerMenu.clicked(menuSlot(10),1,ClickType.THROW,player);
            check(player.getInventory().getItem(10).getCount()==8 && worldItems()==0,"moved item dropped");
        });
        test("chest_menu_throw",() -> {
            reset();SimpleContainer chest=new SimpleContainer(27);chest.setItem(0,locked(8));
            player.containerMenu=ChestMenu.threeRows(7,player.getInventory(),chest);
            player.containerMenu.clicked(0,1,ClickType.THROW,player);
            check(chest.getItem(0).getCount()==8 && worldItems()==0,"chest throw allowed");
            player.containerMenu=player.inventoryMenu;
        });
        test("full_inventory_close_persistent_return",() -> {
            reset();
            for (int i=0;i<36;i++) player.getInventory().setItem(i,new ItemStack(Items.STONE,64));
            player.containerMenu.setCarried(locked(8));player.containerMenu.removed(player);
            check(worldItems()==0 && ItemLock.stored(player).size()==1,"overflow was lost or dropped");
            ItemLock.returnStored(player);check(ItemLock.stored(player).size()==1,"full inventory voided item");
            CompoundTag saved=player.saveWithoutId(new CompoundTag());
            ServerPlayer restored=lifecyclePlayer(server);
            restored.load(saved);check(ItemLock.stored(restored).size()==1,"pending return did not persist");
            restored.getInventory().setItem(5,ItemStack.EMPTY);ItemLock.returnStored(restored);
            check(ItemLock.stored(restored).isEmpty() && restored.getInventory().getItem(5).getCount()==8
                    && ItemLock.isLocked(restored.getInventory().getItem(5)),"return wrong or duplicated");
        });
        test("missing_registry_return_preserved",() -> {
            reset();CompoundTag missing=new CompoundTag();
            missing.putString("id","psa_missing_test:item");missing.putByte("Count",(byte)1);
            ItemLock.stored(player).add(missing.copy());ItemLock.returnStored(player);
            check(ItemLock.stored(player).size()==1 && ItemLock.stored(player).getCompound(0).equals(missing),
                    "unreadable item data discarded");
        });
        test("creative_overflow_and_partial_return",() -> {
            reset();player.setGameMode(net.minecraft.world.level.GameType.CREATIVE);
            for(int i=0;i<36;i++) player.getInventory().setItem(i,new ItemStack(Items.STONE,64));
            player.getInventory().setItem(5,locked(60));ItemLock.stored(player).add(locked(8).save(new CompoundTag()));
            ItemLock.returnStored(player);
            check(player.getInventory().getItem(5).getCount()==64 && ItemLock.stored(player).size()==1
                    && ItemStack.of(ItemLock.stored(player).getCompound(0)).getCount()==4,"partial creative overflow lost");
            player.getInventory().setItem(6,ItemStack.EMPTY);ItemLock.returnStored(player);
            check(ItemLock.stored(player).isEmpty() && player.getInventory().getItem(6).getCount()==4,"remainder duplicated/lost");
            player.setGameMode(net.minecraft.world.level.GameType.SURVIVAL);
        });
        normalWorldDrop(server,false);
    }

    private void normalWorldDrop(MinecraftServer server,boolean whole) {
        reset();ItemStack stack=locked(8);ItemLock.setLocked(stack,false);player.getInventory().setItem(0,stack);
        boolean dropped=player.drop(whole);
        String name=whole?"unlock_allows_stack_drop":"unlock_allows_world_drop";
        results.put(name+"_immediate",Map.of("returned",dropped,"remaining",player.getMainHandItem().getCount(),
                "world_items",worldItems(),"pending",ItemLock.stored(player).size()));
        check(dropped && player.getMainHandItem().getCount()==(whole?0:7),"unlocked Q inventory mutation blocked");
        // Full-pack entity indexes are updated by the normal server tick. Do not
        // skip the entity assertion: inspect the real world after those ticks.
        later(() -> {
            results.put(name+"_after_ticks",Map.of("world_items",worldItems(),"world_quantity",worldQuantity()));
            check(worldItems()==1 && worldQuantity()==(whole?8:1),"unlocked Q world item missing/duplicated");
            results.put(name,"PASS");
            if(!whole) normalWorldDrop(server,true);else normalCursorDrop(server,0);
        });
    }

    private void normalCursorDrop(MinecraftServer server,int button) {
        reset();player.containerMenu.setCarried(new ItemStack(Items.STONE,8));
        player.containerMenu.clicked(-999,button,ClickType.PICKUP,player);
        check(player.containerMenu.getCarried().getCount()==(button==0?0:7),"normal cursor mutation changed");
        later(() -> {
            check(worldItems()==1 && worldQuantity()==(button==0?8:1),"normal cursor item missing/duplicated");
            results.put(button==0?"unlocked_cursor_drop_unchanged":"unlocked_cursor_single_drop_unchanged","PASS");
            if(button==0) normalCursorDrop(server,1);else commandCheck(server);
        });
    }

    private void commandCheck(MinecraftServer server) {
        test("non_op_command_toggle",() -> {
            reset();player.getInventory().setItem(0,new ItemStack(Items.DIAMOND_SHOVEL));
            check(server.getCommands().performPrefixedCommand(player.createCommandSourceStack().withPermission(0),"itemlock")==1
                    && ItemLock.isLocked(player.getMainHandItem()),"normal player cannot lock");
            check(server.getCommands().performPrefixedCommand(player.createCommandSourceStack().withPermission(0),"itemlock unlock")==1
                    && !ItemLock.isLocked(player.getMainHandItem()),"normal player cannot unlock");
        });
        reset();
        lifecycleChecks(server);
    }

    private ServerPlayer lifecyclePlayer(MinecraftServer server) {
        // FakePlayer overrides die() with a no-op. Use the actual ServerPlayer
        // lifecycle with a real in-memory Netty channel (no socket/client).
        // Forge/mod channel-attribute queries also require this channel to exist.
        ServerPlayer p=new ServerPlayer(server,level,new GameProfile(UUID.randomUUID(),"PSALifecycleQA"));
        Connection connection=new Connection(PacketFlow.SERVERBOUND);
        EmbeddedChannel channel=new EmbeddedChannel(connection);lifecycleChannels.add(channel);
        connection.setProtocol(ConnectionProtocol.PLAY);
        p.connection=new ServerGamePacketListenerImpl(server,connection,p);
        connection.setListener(p.connection);
        p.setPos(.5,80,.5);
        return p;
    }

    private void logoutCase(MinecraftServer server,boolean chest) {
        reset();ServerPlayer p=lifecyclePlayer(server);
        for(int i=0;i<36;i++) p.getInventory().setItem(i,new ItemStack(Items.STONE,64));
        p.inventoryMenu.setCarried(locked(chest?3:8));
        if(chest) {
            p.containerMenu=ChestMenu.threeRows(8,p.getInventory(),new SimpleContainer(27));
            p.containerMenu.setCarried(locked(5));
        }
        p.disconnect();server.getPlayerList().remove(p);
        CompoundTag disk;
        try { disk=NbtIo.readCompressed(server.getWorldPath(LevelResource.PLAYER_DATA_DIR)
                .resolve(p.getStringUUID()+".dat").toFile()); }
        catch(Exception ex) { throw new AssertionError("final logout save unavailable",ex); }
        ServerPlayer loaded=lifecyclePlayer(server);loaded.load(disk);
        int quantity=0;for(int i=0;i<ItemLock.stored(loaded).size();i++)
            quantity+=ItemStack.of(ItemLock.stored(loaded).getCompound(i)).getCount();
        check(quantity==8 && p.inventoryMenu.getCarried().isEmpty() && p.containerMenu.getCarried().isEmpty()
                && worldItems()==0,"logout final disk save did not own cursor exactly once");
        loaded.getInventory().setItem(5,ItemStack.EMPTY);ItemLock.returnStored(loaded);
        check(ItemLock.stored(loaded).isEmpty() && loaded.getInventory().getItem(5).getCount()==8
                && ItemLock.isLocked(loaded.getInventory().getItem(5)),"disk reload return lost/duplicated");
    }

    private void lifecycleChecks(MinecraftServer server) {
        test("logout_inventory_cursor_final_disk_save",() -> logoutCase(server,false));
        test("logout_chest_and_inventory_cursor_final_disk_save",() -> logoutCase(server,true));
        reset();ServerPlayer disconnected=lifecyclePlayer(server);disconnected.disconnect();
        check(disconnected.drop(locked(8),false)!=null && ItemLock.stored(disconnected).isEmpty(),
                "post-save disconnected toss was escrowed");
        later(() -> {
            check(worldItems()==1 && worldQuantity()==8,"disconnected fallback item lost");
            results.put("disconnected_toss_fallback_unchanged","PASS");
            deathCheck(server,0);
        });
    }

    private void deathCheck(MinecraftServer server,int scenario) {
        reset();boolean keep=scenario==1;
        level.getGameRules().getRule(GameRules.RULE_KEEPINVENTORY).set(keep,server);
        ServerPlayer p=lifecyclePlayer(server);
        if(scenario==2) p.inventoryMenu.setCarried(locked(8));
        else if(scenario==3) {
            ItemStack cursed=new ItemStack(Items.DIAMOND_SHOVEL);cursed.enchant(Enchantments.VANISHING_CURSE,1);
            ItemLock.setLocked(cursed,true);ItemLock.stored(p).add(cursed.save(new CompoundTag()));
        } else ItemLock.stored(p).add(locked(8).save(new CompoundTag()));
        p.setHealth(0);p.die(p.damageSources().genericKill());
        check(!p.isAlive(),"native player death did not execute");
        ServerPlayer respawned=server.getPlayerList().respawn(p,false);
        if(keep) {
            check(ItemLock.stored(respawned).size()==1,"keepInventory lost escrow on actual respawn");
            ItemLock.returnStored(respawned);
            results.put("death_keep_inventory_return_state",Map.of(
                    "inventory",respawned.getInventory().save(new ListTag()).toString(),
                    "pending",ItemLock.stored(respawned).toString()));
            int lockedCobble=0;
            for(int i=0;i<36;i++) {
                ItemStack stack=respawned.getInventory().getItem(i);
                if(stack.is(Items.COBBLESTONE) && ItemLock.isLocked(stack)) lockedCobble+=stack.getCount();
            }
            check(ItemLock.stored(respawned).isEmpty() && lockedCobble==8,"keepInventory return lost/duplicated");
        } else check(ItemLock.stored(respawned).isEmpty(),"death copied escrow to new player");
        server.getPlayerList().remove(respawned);
        later(() -> {
            int quantity=keep || scenario==3?0:8;
            check(worldQuantity()==quantity && worldItems()==(quantity==0?0:1),"native death drop quantity incorrect");
            String[] names={"death_pending_drop_and_actual_respawn","death_keep_inventory_preserved",
                    "death_cursor_drop_after_actual_respawn","death_vanishing_escrow_matches_inventory"};
            results.put(names[scenario],"PASS");
            if(scenario<3) deathCheck(server,scenario+1);
            else { level.getGameRules().getRule(GameRules.RULE_KEEPINVENTORY).set(false,server);
                reset();trashChecks();dimensionCheck(server); }
        });
    }

    private static Object trashCall(String className,String method,Class<?>[] types,Object... args) {
        try {
            var target=Class.forName("net.blay09.mods.trashslot."+className).getDeclaredMethod(method,types);
            target.setAccessible(true);return target.invoke(null,args);
        } catch(ReflectiveOperationException ex) { throw new AssertionError("Native TrashSlot call failed",ex); }
    }

    private void setTrash(ItemStack stack) {
        trashCall("TrashHelper","setTrashItem",new Class<?>[]{net.minecraft.world.entity.player.Player.class,ItemStack.class},player,stack);
    }
    private ItemStack getTrash() {
        return (ItemStack)trashCall("TrashHelper","getTrashItem",new Class<?>[]{net.minecraft.world.entity.player.Player.class},player);
    }
    private boolean deleteTrashSlot(int index) {
        return (Boolean)trashCall("network.MessageDeleteFromSlot","attemptDeleteFromSlot",
                new Class<?>[]{net.minecraft.world.entity.player.Player.class,net.minecraft.world.inventory.AbstractContainerMenu.class,int.class},
                player,player.containerMenu,menuSlot(index));
    }
    private void clickTrash(boolean right) {
        try {
            Class<?> type=Class.forName("net.blay09.mods.trashslot.network.MessageTrashSlotClick");
            Object message=type.getConstructor(ItemStack.class,boolean.class)
                    .newInstance(player.containerMenu.getCarried().copy(),right);
            type.getMethod("handle",ServerPlayer.class,type).invoke(null,player,message);
        } catch(ReflectiveOperationException ex) { throw new AssertionError("Native TrashSlot click failed",ex); }
    }
    private void trashChecks() {
        boolean installed=ModList.get().isLoaded("trashslot");results.put("trashslot_present",installed);
        if(!installed) return;
        test("trash_slot_delete_locked",() -> {
            reset();setTrash(new ItemStack(Items.STONE,4));player.getInventory().setItem(10,locked(8));
            check(!deleteTrashSlot(10) && player.getInventory().getItem(10).getCount()==8
                    && getTrash().is(Items.STONE) && getTrash().getCount()==4,"trash deletion consumed locked slot");
        });
        for(boolean right:new boolean[]{false,true}) test("trash_slot_cursor_"+(right?"right":"left")+"_locked",() -> {
            reset();setTrash(new ItemStack(Items.STONE,4));player.containerMenu.setCarried(locked(8));
            check(ItemLock.syncTrashSlot(player),"trash preview dispatch failed");clickTrash(right);
            check(player.containerMenu.getCarried().getCount()==8 && ItemLock.isLocked(player.containerMenu.getCarried())
                    && getTrash().is(Items.STONE) && getTrash().getCount()==4 && ItemLock.stored(player).isEmpty(),
                    "trash cursor delete lost or duplicated item");
        });
        test("trash_slot_unlock_delete_unchanged",() -> {
            reset();setTrash(ItemStack.EMPTY);ItemStack stack=locked(8);ItemLock.setLocked(stack,false);
            player.getInventory().setItem(10,stack);
            check(deleteTrashSlot(10) && player.getInventory().getItem(10).isEmpty()
                    && getTrash().is(Items.COBBLESTONE) && getTrash().getCount()==8,"unlocked trash slot changed");
        });
        test("trash_slot_unlock_cursor_unchanged",() -> {
            reset();setTrash(ItemStack.EMPTY);ItemStack stack=locked(8);ItemLock.setLocked(stack,false);
            player.containerMenu.setCarried(stack);clickTrash(false);
            check(player.containerMenu.getCarried().isEmpty() && getTrash().is(Items.COBBLESTONE)
                    && getTrash().getCount()==8,"unlocked trash cursor changed");
        });
        reset();setTrash(ItemStack.EMPTY);
    }

    private void dimensionCheck(MinecraftServer server) {
        reset();ServerLevel destination=server.getLevel(Level.NETHER);
        check(destination!=null,"test nether unavailable");
        ServerPlayer moving=lifecyclePlayer(server);
        if(ModList.get().isLoaded("ftbteams")) {
            // FTB Quests' dimension event requires the real team's data. This
            // initializes its native API, without inventing authentication or
            // bypassing the actual dimension-change handlers.
            try {
                Class<?> type=Class.forName("dev.ftb.mods.ftbteams.data.TeamManagerImpl");
                Object manager=type.getField("INSTANCE").get(null);
                type.getMethod("playerLoggedIn",ServerPlayer.class,UUID.class,String.class)
                        .invoke(manager,moving,moving.getUUID(),moving.getGameProfile().getName());
                check(((java.util.Optional<?>)type.getMethod("getTeamForPlayer",ServerPlayer.class)
                        .invoke(manager,moving)).isPresent(),"native FTB team initialization failed");
                results.put("dimension_ftb_team_initialized",true);
            } catch(ReflectiveOperationException ex) { throw new AssertionError("FTB fixture initialization failed",ex); }
        }
        moving.inventoryMenu.setCarried(locked(8));
        moving.teleportTo(destination,.5,80,.5,0,0);
        check(moving.serverLevel()==destination,"native dimension teleport failed");
        ItemLock.returnStored(moving);
        check(ItemLock.stored(moving).isEmpty() && moving.getInventory().getItem(0).getCount()==8
                && ItemLock.isLocked(moving.getInventory().getItem(0)),"dimension transfer lost locked cursor");
        moving.disconnect();server.getPlayerList().remove(moving);
        later(() -> {
            check(worldItems()==0,"locked cursor dropped in source dimension");
            results.put("dimension_transfer_cursor_preserved","PASS");robotDrop(server,0);
        });
    }

    private void robotDrop(MinecraftServer server,int path) {
        reset();FakePlayer robot=FakePlayerFactory.get(level,new GameProfile(UUID.randomUUID(),"PSAItemLockRobot"));
        robot.setPos(.5,80,.5);robot.getInventory().clearContent();robot.getInventory().selected=0;
        if(path==0) check(robot.drop(locked(8),false)!=null,"fake player direct toss blocked");
        else if(path==1) {
            robot.getInventory().setItem(0,locked(8));
            check(robot.drop(false) && robot.getMainHandItem().getCount()==7,"fake player selected drop blocked");
        } else {
            robot.getInventory().setItem(0,locked(8));
            int slot=-1;
            for(int i=0;i<robot.containerMenu.slots.size();i++) {
                Slot s=robot.containerMenu.getSlot(i);
                if(s.container==robot.getInventory() && s.getContainerSlot()==0) {slot=i;break;}
            }
            check(slot>=0,"fake player GUI slot unavailable");
            robot.containerMenu.clicked(slot,1,ClickType.THROW,robot);
            check(robot.getMainHandItem().isEmpty(),"fake player GUI drop blocked");
        }
        later(() -> {
            check(worldItems()==1 && worldQuantity()==(path==1?1:8) && ItemLock.stored(robot).isEmpty(),
                    "fake player drop lost or escrowed");
            results.put(new String[]{"fake_player_direct_toss_unchanged","fake_player_selected_drop_unchanged",
                    "fake_player_gui_drop_unchanged"}[path],"PASS");
            robot.getInventory().clearContent();if(path<2) robotDrop(server,path+1);else reset();
        });
    }
}
