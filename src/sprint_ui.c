/*
 * sprint_ui.c - Forge Plugin UI for SprintBoost.
 *
 * This translation unit is deliberately compiled SOFT-FLOAT (softfp), because
 * Forge's cimgui bridge (runtime/forge_imgui.c) uses the softfp calling
 * convention.  The game hooks in sprint_boost.c must stay hard-float, so the
 * UI lives here and communicates through the shared float g_move_value and
 * the no-float function sprint_boost_apply_speed().
 *
 * One SliderFloat shows the speed in multiplier units ("%.2fx"):
 *   - dragging the bar adjusts 1.00x..5.00x (ImGui clamps drags itself);
 *   - clicking the number in the middle of the bar enters text input
 *     (plain click is turned into ImGui's Ctrl+Click text-input activation);
 *   - typed values are NOT clamped by ImGui (no ImGuiSliderFlags_AlwaysClamp):
 *     typing 10 keeps 10.00x, typing 10000 keeps 10000.00x;
 *   - dragging afterwards clamps it back into the slider range.
 */
#include <stdint.h>

#define EXPORT __attribute__((visibility("default")))

#define MOVE_SLIDER_MIN 1.0f
#define MOVE_SLIDER_MAX 5.0f

/* Guest 32-bit ImVec2 as the cimgui bridge mirrors it. */
typedef struct {
    float x, y;
} ImVec2_c;

extern float g_move_value;                 /* sprint_boost.c (hard-float TU) */
extern void sprint_boost_apply_speed(void); /* no float args: ABI-safe cross call */

extern int igSliderFloat(const char *label, float *v, float v_min, float v_max,
                         const char *format, int flags);
extern void igTextUnformatted(const char *text, const char *text_end);
extern void igSpacing(void);
extern void *igGetIO_Nil(void);
extern int igIsMouseClicked_Bool(int button, int repeat);
extern int igIsMouseHoveringRect(ImVec2_c r_min, ImVec2_c r_max, int clip);
/* These two use an sret pointer in r0 in Forge's cimgui bridge. */
extern void igGetItemRectMin(ImVec2_c *out);
extern void igGetItemRectMax(ImVec2_c *out);

/*
 * Forge's guest ImGuiIO mirror has a different layout from the host's
 * ImGuiIO.  runtime/forge_imgui_thunks.inc maps guest 184..204 to host
 * 232..252 as one raw block; host KeyCtrl at 244 is therefore guest offset
 * 184 + (244 - 232) = 196.  IO is a "hot" mirror, so writing the guest mirror
 * before an ig* call pushes the byte to the host object for that call;
 * restoring it afterwards keeps normal input unaffected.
 */
#define GUEST_IMGUI_IO_KEY_CTRL 196u

static ImVec2_c g_slider_rect_min;
static ImVec2_c g_slider_rect_max;
static int g_have_slider_rect;

EXPORT void forge_onImGuiRender(void)
{
    float before = g_move_value;
    int force_ctrl = 0;

    /*
     * The label is "##speed" (hidden ID only), so the item rect is exactly the
     * slider frame.  The value text is centred in it; clicking that centre
     * area should enter text input.  The rect is stored from the previous
     * frame because the click has to be seen before SliderFloat runs.
     */
    if (g_have_slider_rect) {
        float center = (g_slider_rect_min.x + g_slider_rect_max.x) * 0.5f;
        float half = (g_slider_rect_max.x - g_slider_rect_min.x) * 0.25f;
        if (half > 90.0f)
            half = 90.0f;
        if (half < 20.0f)
            half = 20.0f;
        ImVec2_c zone_min = { center - half, g_slider_rect_min.y };
        ImVec2_c zone_max = { center + half, g_slider_rect_max.y };
        if (igIsMouseClicked_Bool(0, 0) && igIsMouseHoveringRect(zone_min, zone_max, 0))
            force_ctrl = 1;
    }

    unsigned char *io = (unsigned char *)igGetIO_Nil();
    unsigned char saved_ctrl = 0;
    if (io) {
        saved_ctrl = io[GUEST_IMGUI_IO_KEY_CTRL];
        if (force_ctrl)
            io[GUEST_IMGUI_IO_KEY_CTRL] = 1;
    }

    igSpacing();
    igTextUnformatted("SprintBoost - movement speed", 0);
    igSliderFloat("##speed", &g_move_value, MOVE_SLIDER_MIN, MOVE_SLIDER_MAX, "%.2fx", 0);
    if (io)
        io[GUEST_IMGUI_IO_KEY_CTRL] = saved_ctrl;

    igGetItemRectMin(&g_slider_rect_min);
    igGetItemRectMax(&g_slider_rect_max);
    g_have_slider_rect = 1;

    igTextUnformatted("Click the number in the bar to type (2 = 2x).", 0);
    igTextUnformatted("Drag the bar to adjust 1.00x - 5.00x.", 0);
    igTextUnformatted("Typed values are not capped (e.g. 10 or 10000).", 0);
    igTextUnformatted("Climb jump follows the speed (2x -> 3x, 5x -> 9x).", 0);
    igTextUnformatted("Resets to 2.00x when the game restarts.", 0);

    if (g_move_value != before)
        sprint_boost_apply_speed();
}
