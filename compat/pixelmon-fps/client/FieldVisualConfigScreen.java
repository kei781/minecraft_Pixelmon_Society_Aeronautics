package dev.psa.pixelmonfps.client;

import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/** Forge Mods -> Config screen for the two independent field-only choices. */
public final class FieldVisualConfigScreen extends Screen {
    private static final String KEY = "screen.psapixelmonfieldvisuals.";
    private final Screen parent;

    public FieldVisualConfigScreen(Screen parent) {
        super(Component.m_237115_(KEY + "title"));
        this.parent = parent;
    }

    private static Component label(String name, boolean enabled) {
        return Component.m_237110_(KEY + name,
                Component.m_237115_(KEY + (enabled ? "on" : "off")));
    }

    @Override
    protected void m_7856_() {
        int width = Math.min(230, this.f_96543_ - 16);
        int left = (this.f_96543_ - width) / 2;
        int top = Math.max(4, (this.f_96544_ - 116) / 2);
        this.m_142416_(Button.m_253074_(label("animation", FieldVisualOptions.animateInField()), button -> {
            if (FieldVisualOptions.setAnimateInField(!FieldVisualOptions.animateInField())) {
                button.m_93666_(label("animation", FieldVisualOptions.animateInField()));
            }
        }).m_252987_(left, top + 20, width, 20).m_253136_());
        this.m_142416_(Button.m_253074_(label("shadows", FieldVisualOptions.shadowsInField()), button -> {
            if (FieldVisualOptions.setShadowsInField(!FieldVisualOptions.shadowsInField())) {
                button.m_93666_(label("shadows", FieldVisualOptions.shadowsInField()));
            }
        }).m_252987_(left, top + 44, width, 20).m_253136_());
        this.m_142416_(Button.m_253074_(Component.m_237115_(KEY + "done"), button -> m_7379_())
                .m_252987_((this.f_96543_ - Math.min(100, width)) / 2,
                        top + 90, Math.min(100, width), 20).m_253136_());
    }

    @Override
    public void m_88315_(GuiGraphics graphics, int mouseX, int mouseY, float partialTick) {
        this.m_280273_(graphics);
        super.m_88315_(graphics, mouseX, mouseY, partialTick);
        int top = Math.max(4, (this.f_96544_ - 116) / 2);
        int center = this.f_96543_ / 2;
        graphics.m_280653_(this.f_96547_, this.f_96539_, center, top + 2, 0xFFFFFF);
        graphics.m_280653_(this.f_96547_, Component.m_237115_(KEY + "battle_note"),
                center, top + 70, 0xAAAAAA);
        if (FieldVisualOptions.hasReadError() || FieldVisualOptions.hasWriteError()) {
            graphics.m_280653_(this.f_96547_, Component.m_237115_(KEY
                    + (FieldVisualOptions.hasWriteError() ? "write_error" : "read_error")),
                    center, top + 80, 0xFF7777);
        }
    }

    @Override
    public void m_7379_() {
        this.f_96541_.m_91152_(parent);
    }
}
