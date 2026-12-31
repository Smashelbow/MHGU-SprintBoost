/*
 * sprint_boost.c - MHGU 1.4.0 Forge plugin (Android Recomp / PC Recomp)
 *
 * Sprint effect, only while ALL of these hold:
 *   - the local hunter is in a quest (0002:0002) or village (0002:03ea);
 *   - the weapon is sheathed (player + 0x114C == 0);
 *   - R is held (Switch NpadButton R, forge_input_isDown(7));
 *   - the hunter is actually in the normal sheathed sprint action (0002:0002);
 *   - no living large monster in the hunter's area has noticed or aggroed
 *     this hunter.
 * The Forge menu sets the main movement multiplier (default x2 in a quest).
 * Village travel, animation, slope animation, dune-crest air travel and
 * step-down travel are derived from it (default: x1.5, x1.2, x1.2, x5/3 and
 * the mode's move multiplier).  The animation target is pinned to the
 * flat-ground base rate so slopes do not speed it up, ground displacement is
 * compensated to keep the total travel target, and the stamina lost between
 * frames while that sprint continues is put back.
 *
 * Climb enhancement: in a quest, while no large monster notices or aggroes
 * the hunter (out of combat), a vertical B-button climb jump gets its
 * X/Y/Z displacement multiplied by 3 (animation rate stays original), and
 * climb-chain / jump stamina is kept from dropping.  Holding R is not
 * required for climbing.  All ordinary climb movement and animation keep
 * their original speed; horizontal climb gets no displacement boost.
 *
 * Releasing R, drawing the weapon, leaving sprint, leaving the quest, or a
 * large monster starting to notice / aggro the hunter ends the sprint effect
 * at once.  Climbing does not depend on R or sheathe state; it ends when the
 * hunter leaves the quest or a large monster notices / aggroes the hunter.
 * Pushing the stick without R only walks (a different action), so it never
 * triggers the sprint plugin.
 */
#include <stdbool.h>
#include <stdint.h>

typedef uint32_t u32;
typedef uint16_t u16;
typedef uint8_t u8;
typedef int32_t s32;

typedef struct {
    u16 major, minor, patch;
    char name[64];
} ForgePluginInfo;

/* Forge's hook handle as used by the current Recomp Forge ABI (24 bytes). */
typedef struct {
    u32 target;
    u32 detour;
    u32 original;
    u32 reserved[3];
} ForgeHook;

extern u32 forge_mem_getMainTextAddr(void);
extern void forge_hook_create(ForgeHook *hook, u32 target, u32 detour, u32 *original);
extern u32 forge_input_isDown(u32 button);
extern void forge_log(int level, const char *fmt, ...);

/*
 * Forge's cimgui bridge (runtime/forge_imgui.c) is softfp, while the game
 * hooks in this plugin need hard-float.  The widgets used here take only
 * integer and pointer arguments, which are passed in r0-r3/stack identically
 * under both conventions, so they can be called directly.
 */
extern int igSliderInt(const char *label, int *v, int v_min, int v_max,
                       const char *format, int flags);
extern int igInputInt(const char *label, int *v, int step, int step_fast, int flags);
extern void igTextUnformatted(const char *text, const char *text_end);
extern void igText(const char *fmt, ...);
extern void igSpacing(void);

#define EXPORT __attribute__((visibility("default")))

/*
 * Runtime global addresses (main is loaded at 0x00200000 and these already
 * include that base; do NOT add forge_mem_getMainTextAddr() to them).
 */
#define RT_GOT_PLAYERS         0x1A85B58u  /* sPlayer * */
#define RT_GOT_GAMECTL         0x1A8CA48u  /* sGameControl * */
#define RT_GOT_SENEMY          0x1A51FE0u  /* sEnemy * */

/* Offsets from the main module base (forge_mem_getMainTextAddr). */
#define OFF_FN_LOCAL_HUNTER    0x276278u   /* uPlayer *Is(sPlayer *) */
#define OFF_SET_MOTION_RATE    0x53A0F8u   /* void (uPlayer *, float rate) */
#define OFF_SET_MOTION_RATE2   0x53A154u   /* void (uPlayer *, float rate) for motion slot 1 */
#define OFF_MOTION_UPDATE      0x954A68u   /* void (uPlayer *): evaluates motions and integrates root displacement */

/* uPlayer / object offsets (verified against MHGU 1.4.0 and Recomp notes). */
#define PL_SLOTS               0x1Cu       /* sPlayer: 4 hunter pointers */
#define PL_AREA                0x1054u     /* u8: current area */
#define PL_DRAWN               0x114Cu     /* u8: 1 weapon out, 0 sheathed */
#define PL_LOCAL_FLAG          0x13CCu     /* u32: diagnostics only (bit 0 = pad-reading local hunter) */
#define PL_MODE                0x13C8u     /* u32: 0 quest, 1 hub, ... */
#define PL_STAMINA             0x13E0u     /* float */
#define PL_STAMINA_MAX         0x13E4u     /* float */
#define PL_ACT_GROUP           0x2506u     /* u16 */
#define PL_ACT_NO              0x250Au     /* u16 */

/* sGameControl + 0x30 is the slot (0..3) this console's hunter uses. */
#define GAMECTL_MY_SLOT        0x30u

#define MAX_LARGE_MONSTERS     10
#define ENEMY_LIST             0x1Cu       /* sEnemy: 10 live enemy pointers */
#define EN_INFO_PTR            0x1428u     /* enemy: status block pointer */
#define INFO_NET_ID            0x1B6u      /* u16: < 10000 = large monster */
#define INFO_HP                0x370u      /* s32: current HP */
#define INFO_AGGRO_PLAYER      0x254u      /* s32[4]: attention score per hunter slot */
#define INFO_NOTICE_PLAYER     0x29Cu      /* u32[4]: noticing meter per hunter slot, 0..20000 */

#define ACTION_SHEATHED_SPRINT_GROUP 2u
#define ACTION_SHEATHED_SPRINT_NO    2u
#define ACTION_VILLAGE_SPRINT_NO     0x03EAu
#define ACTION_AIR_GROUP             4u
#define ACTION_AIR_FALL_NO           0u
#define ACTION_AIR_FALL2_NO          3u
#define ACTION_LAND_A_NO             0x17u
#define ACTION_LAND_B_NO             0x16u
#define ACTION_LAND_C_NO             0x15u
#define ACTION_STEP_DOWN_2C_NO       0x0Cu
#define ACTION_COMMON_GROUP          1u
#define ACTION_STEP_DOWN_NO          0x04u
#define ACTION_CLIMB_8_NO           0x08u
#define ACTION_CLIMB_START_NO       0x09u
#define ACTION_CLIMB_10_NO          0x0Au
#define ACTION_CLIMB_11_NO          0x0Bu
#define ACTION_CLIMB_12_NO          0x0Cu
#define ACTION_CLIMB_1E_NO          0x1Eu
#define ACTION_CLIMB_1F_NO          0x1Fu
#define ACTION_CLIMB_20_NO          0x20u
#define ACTION_CLIMB_21_NO          0x21u
#define ACTION_CLIMB_22_NO          0x22u
#define ACTION_CLIMB_23_NO          0x23u
#define ACTION_CLIMB_27_NO          0x27u
#define ACTION_CLIMB_28_NO          0x28u
#define ACTION_CLIMB_29_NO          0x29u
#define ACTION_CLIMB_2A_NO          0x2Au
#define ACTION_CLIMB_2B_NO          0x2Bu
#define ACTION_CLIMB_2C_NO          0x2Cu
#define ACTION_CLIMB_69_NO          0x69u
#define ACTION_CLIMB_END_NO         0x8Cu
#define MOMENTUM_MAX_FRAMES          240u

#define NpadButton_R           7u
#define NpadButton_B           1u
#define SPRINT_MULTIPLIER      2.0f
#define VILLAGE_SPRINT_MULTIPLIER 1.5f
/* Vertical B jump/burst displacement multiplier (horizontal stays original). */
#define CLIMB_JUMP_DISTANCE_MULTIPLIER 3.0f
#define CLIMB_BURST_FRAMES          15u
#define MOVE_PERCENT_DEFAULT      200
#define MOVE_SLIDER_MIN           100
#define MOVE_SLIDER_MAX           500
#define MOVE_INPUT_MIN            100
#define MOVE_INPUT_MAX            1000
#define FLAT_SPRINT_BASE_RATE  1.25f  /* flat-ground sprint base seen in traces (+0x14B0) */
#define ANIMATION_RATE_MULTIPLIER 1.2f  /* at default MOVE_PERCENT_DEFAULT */
#define AIR_SPEED_MULTIPLIER   (5.0f / 3.0f)  /* dune crest: at default MOVE_PERCENT_DEFAULT */
/*
 * The Forge menu selects the movement multiplier (default 2.0x, 100%-300%).
 * Animation, village, dune-crest and step-down multipliers are derived from
 * it by linear interpolation between vanilla (100% = all original speed) and
 * the current default (200% = move 2.0, animation 1.2, village 1.5, dune
 * crest 5/3, step-down = move).  The movement target is applied around the
 * player's per-frame motion
 * evaluator (main+0x954A68): it writes position at player+0x40/+0x44/+0x48
 * from root motion.  We let it run at the derived animation rate, then scale
 * the horizontal delta it just produced by g_sprint_target/g_anim_multiplier,
 * giving g_sprint_target travel.
 */
#define ROOT_MOTION_BOOST (SPRINT_MULTIPLIER / ANIMATION_RATE_MULTIPLIER)

enum {
    LOG_DEBUG = 0,
    LOG_INFO = 1,
    LOG_WARN = 2,
    LOG_ERROR = 3,
};

enum {
    DENY_NONE = 0,
    DENY_NO_HUNTER,
    DENY_NOT_IN_QUEST,
    DENY_R_NOT_HELD,
    DENY_WEAPON_DRAWN,
    DENY_NOT_SPRINTING,
    DENY_MONSTER_AWARE,
};

static u32 g_main;
static ForgeHook g_rate_hook;
static ForgeHook g_rate2_hook;
static ForgeHook g_motion_hook;
static bool g_rate_hooked;
static bool g_update_seen;
static bool g_hook_failed;
static u32 g_preinstall_frames;
static bool g_momentum;
static u32 g_momentum_frames;
static bool g_air_tracked;
static u32 g_air_hunter;
static float g_air_prev_x;
static float g_air_prev_z;
static bool g_step_tracked;
static u32 g_step_hunter;
static float g_step_prev_x;
static float g_step_prev_z;
static float g_sprint_target = SPRINT_MULTIPLIER;

/*
 * Forge Plugin UI setting: main movement speed in percent (200 = 2.0x).
 * The other sprint speeds below are derived from it (see update_derived_speeds).
 * At the defaults the derived values equal the original constants above.
 */
static int g_move_percent = MOVE_PERCENT_DEFAULT;
static int g_move_slider_percent = MOVE_PERCENT_DEFAULT;
static int g_move_applied_percent = MOVE_PERCENT_DEFAULT;
static float g_move_multiplier = SPRINT_MULTIPLIER;
static float g_anim_multiplier = ANIMATION_RATE_MULTIPLIER;
static float g_village_target = VILLAGE_SPRINT_MULTIPLIER;
static float g_air_multiplier = AIR_SPEED_MULTIPLIER;

/* State of the latest SetMotionRate call for the local hunter's sprint. */
static u32 g_rate_hunter;
static float g_rate_base;
static bool g_rate_tracked;
static bool g_rate_scaled;
static float g_motion_delta_boost = ROOT_MOTION_BOOST;
/* Slot 1 (the slope-corrective locomotion layer) uses the same animation factor. */
static float g_anim_factor = ANIMATION_RATE_MULTIPLIER;
static u32 g_rate2_hunter;
static float g_rate2_base;
static bool g_rate2_tracked;
static bool g_rate2_scaled;
static u32 g_trace_counter;

/* Climb jump: horizontal delta boost and infinite stamina during the climb chain. */
static bool g_climb_b_latch;
static u32 g_climb_burst_frames;
static u32 g_climb_track_hunter;
static bool g_climb_jump_tracked;
static float g_climb_jump_prev_x;
static float g_climb_jump_prev_y;
static float g_climb_jump_prev_z;
static u32 g_jump_trace_counter;
static bool g_jump_was_active;
static u32 g_jump_was_hunter;
static u32 g_watch_hunter;
static u32 g_watch_last_action;
static bool g_watch_valid;
static u32 g_climb_stamina_hunter;
static float g_climb_stamina_baseline;
static bool g_climb_stamina_tracked;

/* Gate state computed once per frame in forge_onUpdate. */
static u32 g_active_hunter;
static bool g_active;
static bool g_have_state;
static u32 g_diag_frames;

/*
 * Set only when the local-slot hunter is in a real quest.  Until then
 * motion_rate_detour is a pure pass-through: save select / loading models
 * are never inspected or modified.
 */
static u32 g_quest_hunter;
static bool g_quest_ready;

/* Sprint stamina baseline (correction is 100%: every debit is put back). */
static u32 g_stamina_hunter;
static float g_stamina_baseline;
static bool g_stamina_tracked;

/* Diagnostics for the transition log. */
static u32 g_diag_monsters;
static u32 g_diag_aware_netid;
static s32 g_diag_aggro;
static u32 g_diag_notice;

typedef void (*SetMotionRateFn)(u32 actor, float rate);
typedef void (*MotionUpdateFn)(u32 actor);

static inline u32 read32(u32 address)
{
    return *(volatile u32 *)(uintptr_t)address;
}

static inline u16 read16(u32 address)
{
    return *(volatile u16 *)(uintptr_t)address;
}

static inline u8 read8(u32 address)
{
    return *(volatile u8 *)(uintptr_t)address;
}

static inline float read_float(u32 address)
{
    return *(volatile float *)(uintptr_t)address;
}

static inline void write_float(u32 address, float value)
{
    *(volatile float *)(uintptr_t)address = value;
}

static inline u32 float_bits(float value)
{
    union {
        float f;
        u32 u;
    } v;
    v.f = value;
    return v.u;
}

/*
 * Two separate out-of-line calls keep the compiler from turning the scaled /
 * unscaled choice into a VFP conditional-select instruction; the AArch32
 * interpreter used by some Recomp builds does not execute every VSEL form.
 */
__attribute__((noinline))
static void call_motion_rate_plain(u32 actor, float rate)
{
    ((SetMotionRateFn)(uintptr_t)g_rate_hook.original)(actor, rate);
}

__attribute__((noinline))
static void call_motion_rate_scaled(u32 actor, float rate, bool is_sprint)
{
    /*
     * Uphill and downhill change the rate the game passes to SetMotionRate;
     * using it directly made slope animations run faster than flat ground.
     * For sprint actions pin the animation target to the flat-ground base
     * rate so uphill and downhill animate at the same speed as flat ground.
     * Non-sprint states in the momentum chain (air/landing/step-down) keep
     * the incoming rate.  Ground delta compensation uses the incoming rate
     * and the effective animation rate, so total travel still stays at
     * g_sprint_target (quest 2x, village 1.5x).
     */
    float base = rate;
    if (is_sprint)
        base = FLAT_SPRINT_BASE_RATE;
    float effective = base * g_anim_multiplier;
    g_anim_factor = effective / rate;
    g_motion_delta_boost = g_sprint_target * rate / effective;
    ((SetMotionRateFn)(uintptr_t)g_rate_hook.original)(actor, effective);
}

__attribute__((noinline))
static void call_motion_rate2_plain(u32 actor, float rate)
{
    ((SetMotionRateFn)(uintptr_t)g_rate2_hook.original)(actor, rate);
}

__attribute__((noinline))
static void call_motion_rate2_scaled(u32 actor, float rate)
{
    ((SetMotionRateFn)(uintptr_t)g_rate2_hook.original)(actor, rate * g_anim_factor);
}

/* Guest heap / player pointers are 32-bit addresses above the null page. */
static inline bool sane_pointer(u32 p)
{
    return p >= 0x08000000u && p < 0xE0000000u && (p & 3u) == 0u;
}

static u32 local_slot(void)
{
    u32 gc = read32(RT_GOT_GAMECTL);
    if (!sane_pointer(gc))
        return 4u;
    u32 slot = read32(gc + GAMECTL_MY_SLOT);
    return slot < 4u ? slot : 4u;
}

static u32 local_hunter(void)
{
    u32 gc = read32(RT_GOT_GAMECTL);
    u32 sp = read32(RT_GOT_PLAYERS);
    if (!sane_pointer(gc) || !sane_pointer(sp))
        return 0u;
    u32 slot = read32(gc + GAMECTL_MY_SLOT);
    if (slot >= 4u)
        return 0u;
    u32 hunter = read32(sp + PL_SLOTS + 4u * slot);
    return sane_pointer(hunter) ? hunter : 0u;
}

/*
 * A large monster counts as having discovered the hunter when it is alive,
 * in the hunter's area, and either its per-hunter noticing meter is no
 * longer zero or its attention/aggro score for this hunter is positive.
 * Using the noticing meter > 0 ends the effect as soon as a monster starts
 * paying attention, before the actual detection animation/attack.
 */
static void scan_large_monsters(u32 hunter, u32 slot)
{
    g_diag_monsters = 0;
    g_diag_aware_netid = 0;
    g_diag_aggro = 0;
    g_diag_notice = 0;

    u32 sen = read32(RT_GOT_SENEMY);
    if (!sane_pointer(sen) || !hunter || slot >= 4u)
        return;

    u8 hunter_area = read8(hunter + PL_AREA);
    for (u32 i = 0; i < MAX_LARGE_MONSTERS; i++) {
        u32 enemy = read32(sen + ENEMY_LIST + 4u * i);
        if (!sane_pointer(enemy))
            continue;
        u32 info = read32(enemy + EN_INFO_PTR);
        if (!sane_pointer(info))
            continue;
        if (read16(info + INFO_NET_ID) >= 10000u)  /* not a large monster */
            continue;
        if ((s32)read32(info + INFO_HP) <= 0)      /* dead / carcass */
            continue;
        if (read8(enemy + PL_AREA) != hunter_area)
            continue;

        g_diag_monsters++;
        s32 aggro = (s32)read32(info + INFO_AGGRO_PLAYER + 4u * slot);
        u32 notice = read32(info + INFO_NOTICE_PLAYER + 4u * slot);
        if (aggro > 0 || notice > 0) {
            g_diag_aware_netid = read16(info + INFO_NET_ID);
            g_diag_aggro = aggro;
            g_diag_notice = notice;
            return;
        }
    }
}

static bool action_is_sprint(u16 group, u16 act)
{
    return group == ACTION_SHEATHED_SPRINT_GROUP &&
           (act == ACTION_SHEATHED_SPRINT_NO || act == ACTION_VILLAGE_SPRINT_NO);
}

static bool action_is_landing(u16 group, u16 act)
{
    return group == ACTION_SHEATHED_SPRINT_GROUP &&
           (act == ACTION_LAND_A_NO || act == ACTION_LAND_B_NO ||
            act == ACTION_LAND_C_NO);
}

static bool action_is_air(u16 group, u16 act)
{
    return group == ACTION_AIR_GROUP &&
           (act == ACTION_AIR_FALL_NO || act == ACTION_AIR_FALL2_NO);
}

static bool action_is_step_down(u16 group, u16 act)
{
    return (group == ACTION_COMMON_GROUP && act == ACTION_STEP_DOWN_NO) ||
           (group == ACTION_SHEATHED_SPRINT_GROUP &&
            act == ACTION_STEP_DOWN_2C_NO);
}

static bool action_is_follow(u16 group, u16 act)
{
    return action_is_landing(group, act) || action_is_air(group, act) ||
           action_is_step_down(group, act);
}

static bool action_is_boosted(u16 group, u16 act)
{
    return action_is_sprint(group, act) || action_is_follow(group, act);
}

/*
 * All climbing states seen in the 2026-12-28 device logs (action group 1).
 * 08/09/0a/0b/0c are basic wall states; 1e/1f/20/21/22/23/27/28/29 are
 * ordinary up/down/sideways movement and transitions; 2a/2b/2c are the
 * B-triggered jump variants; 69/8c are seen around reaching/leaving the edge.
 */
static bool action_is_climb_context(u16 group, u16 act)
{
    if (group != ACTION_COMMON_GROUP)
        return false;
    return act == ACTION_CLIMB_8_NO ||
           act == ACTION_CLIMB_START_NO ||
           act == ACTION_CLIMB_10_NO ||
           act == ACTION_CLIMB_11_NO ||
           act == ACTION_CLIMB_12_NO ||
           act == ACTION_CLIMB_1E_NO ||
           act == ACTION_CLIMB_1F_NO ||
           act == ACTION_CLIMB_20_NO ||
           act == ACTION_CLIMB_21_NO ||
           act == ACTION_CLIMB_22_NO ||
           act == ACTION_CLIMB_23_NO ||
           act == ACTION_CLIMB_27_NO ||
           act == ACTION_CLIMB_28_NO ||
           act == ACTION_CLIMB_29_NO ||
           act == ACTION_CLIMB_2A_NO ||
           act == ACTION_CLIMB_2B_NO ||
           act == ACTION_CLIMB_2C_NO ||
           act == ACTION_CLIMB_69_NO ||
           act == ACTION_CLIMB_END_NO;
}

/*
 * B-button vertical climb-jump movement states.  The device log shows
 * 001e/001f are ordinary up/down climb states, while 2a/2c are what follow an
 * actual B press for the vertical jump.  2b is the horizontal fast variant;
 * horizontal motion stays at its original speed, not as a jump.
 */
static bool action_is_climb_boosted_motion(u16 group, u16 act)
{
    if (group != ACTION_COMMON_GROUP)
        return false;
    return act == ACTION_CLIMB_2A_NO ||
           act == ACTION_CLIMB_2C_NO;
}

/*
 * B-button vertical climb jump.  The upward chain observed on device is
 * 0001:0008 -> 0001:001e -> 0001:002a -> 0001:002c -> 0001:008c, with B
 * pressed at or just before the 002a transition.  2b is horizontal motion
 * and stays at original speed, not a vertical jump.
 */
static bool action_is_climb_jump(u16 group, u16 act)
{
    return action_is_climb_boosted_motion(group, act);
}

/* Any climbing motion except edge/end transitions can carry a B jump burst. */
static bool action_is_climb_motion(u16 group, u16 act)
{
    if (!action_is_climb_context(group, act))
        return false;
    return act != ACTION_CLIMB_69_NO && act != ACTION_CLIMB_END_NO;
}

/* The per-frame motion evaluator integrates these states' horizontal delta. */
static bool action_uses_motion_delta(u16 group, u16 act)
{
    return action_is_sprint(group, act) || action_is_landing(group, act);
}

static int deny_reason(u32 hunter, u32 slot, bool monster_aware)
{
    if (!hunter || slot >= 4u)
        return DENY_NO_HUNTER;
    if (read32(hunter + PL_MODE) > 1u)
        return DENY_NOT_IN_QUEST;
    if (!forge_input_isDown(NpadButton_R))
        return DENY_R_NOT_HELD;
    if (read8(hunter + PL_DRAWN) != 0u)
        return DENY_WEAPON_DRAWN;

    if (monster_aware)
        return DENY_MONSTER_AWARE;
    return DENY_NONE;
}

static const char *deny_name(int reason)
{
    switch (reason) {
    case DENY_NONE:            return "active";
    case DENY_NO_HUNTER:       return "no local hunter";
    case DENY_NOT_IN_QUEST:    return "not in quest/village";
    case DENY_R_NOT_HELD:      return "R released";
    case DENY_WEAPON_DRAWN:    return "weapon drawn";
    case DENY_NOT_SPRINTING:   return "not in sprint/air/landing momentum state";
    case DENY_MONSTER_AWARE:   return "large monster noticing/aggro";
    default:                   return "unknown";
    }
}

/*
 * The game calls SetMotionRate for all sorts of actors (hunters, monsters,
 * objects, loading-screen models).  While no fully active quest hunter has
 * been seen this detour does nothing except call the original function.
 * Once a quest hunter is known, only calls while it is in the sprint / air /
 * landing momentum states are tracked.  No floating-point comparison runs on
 * the loading/menu fast path.
 */
static void motion_rate_detour(u32 actor, float rate)
{
    SetMotionRateFn original = (SetMotionRateFn)(uintptr_t)g_rate_hook.original;
    bool multiply = false;
    bool is_sprint = false;

    if (g_quest_ready && actor && actor == g_quest_hunter) {
        u16 group = read16(actor + PL_ACT_GROUP);
        u16 act = read16(actor + PL_ACT_NO);
        if (action_is_boosted(group, act)) {
            u32 bits = float_bits(rate);
            if (bits != 0u && (bits & 0x80000000u) == 0u) {  /* rate > 0, integer test */
                g_rate_hunter = actor;
                g_rate_base = rate;
                g_rate_tracked = true;
                g_rate_scaled = g_active && actor == g_active_hunter;
                multiply = g_rate_scaled;
                is_sprint = action_is_sprint(group, act);
            } else {
                g_rate_tracked = false;
                g_rate_scaled = false;
            }
        } else if (g_rate_tracked && actor == g_rate_hunter) {
            g_rate_tracked = false;
            g_rate_scaled = false;
        }
    }

    if (original) {
        if (multiply)
            call_motion_rate_scaled(actor, rate, is_sprint);
        else
            call_motion_rate_plain(actor, rate);
    }
}

/*
 * The player update calls this immediately after SetMotionRate, with the
 * second animation slot's rate.  Slot 0 carries the base run layer, slot 1
 * the slope corrective layer (uphill 90 / downhill 91 in the traces); scaling
 * only slot 0 is why the visible slope animation never sped up.
 */
static void motion_rate2_detour(u32 actor, float rate)
{
    SetMotionRateFn original = (SetMotionRateFn)(uintptr_t)g_rate2_hook.original;
    bool multiply = false;

    if (g_quest_ready && actor && actor == g_quest_hunter) {
        u16 group = read16(actor + PL_ACT_GROUP);
        u16 act = read16(actor + PL_ACT_NO);
        if (action_is_boosted(group, act)) {
            u32 bits = float_bits(rate);
            if (bits != 0u && (bits & 0x80000000u) == 0u) {  /* rate > 0 */
                g_rate2_hunter = actor;
                g_rate2_base = rate;
                g_rate2_tracked = true;
                g_rate2_scaled = g_active && actor == g_active_hunter;
                multiply = g_rate2_scaled;
            } else {
                g_rate2_tracked = false;
                g_rate2_scaled = false;
            }
        } else if (g_rate2_tracked && actor == g_rate2_hunter) {
            g_rate2_tracked = false;
            g_rate2_scaled = false;
        }
    }

    if (original) {
        if (multiply)
            call_motion_rate2_scaled(actor, rate);
        else
            call_motion_rate2_plain(actor, rate);
    }
}

/*
 * main+0x954A68 evaluates the loaded motions and integrates root displacement
 * into the object's position (+0x40 x, +0x44 y, +0x48 z).  A character update
 * calls it once per update, including steady sprinting (unlike the inner blend
 * routine at 0x53A5BC, which only runs during old/new motion transitions).
 * Around the original call we scale only the horizontal displacement; Y is
 * left to the game's slope/height logic.
 */
static void motion_update_detour(u32 actor)
{
    MotionUpdateFn original = (MotionUpdateFn)(uintptr_t)g_motion_hook.original;
    bool boost = g_active && actor && actor == g_active_hunter &&
                 action_uses_motion_delta(read16(actor + PL_ACT_GROUP),
                                          read16(actor + PL_ACT_NO));
    float before_x = 0.0f;
    float before_z = 0.0f;
    if (boost) {
        before_x = read_float(actor + 0x40u);
        before_z = read_float(actor + 0x48u);
    }
    if (original) {
        original(actor);
        if (boost) {
            float dx = read_float(actor + 0x40u) - before_x;
            float dz = read_float(actor + 0x48u) - before_z;
            /* Ignore pathological jumps; normal sprint steps are far below this. */
            if (dx > -200.0f && dx < 200.0f && dz > -200.0f && dz < 200.0f) {
                write_float(actor + 0x40u, before_x + dx * g_motion_delta_boost);
                write_float(actor + 0x48u, before_z + dz * g_motion_delta_boost);
            }
        }
    }
}

static void update_boosted_sprint_stamina(u32 hunter, u32 slot, bool active)
{
    if (!active || slot >= 4u ||
        !action_is_sprint(read16(hunter + PL_ACT_GROUP),
                          read16(hunter + PL_ACT_NO))) {
        g_stamina_tracked = false;
        return;
    }

    float current = read_float(hunter + PL_STAMINA);
    float limit = read_float(hunter + PL_STAMINA_MAX);
    if (!(limit > 0.0f) || !(current >= 0.0f && current <= limit)) {
        g_stamina_tracked = false;
        return;
    }

    if (g_stamina_tracked && hunter == g_stamina_hunter) {
        float baseline = g_stamina_baseline;
        /* Both values are positive: IEEE-754 bit order equals numeric order. */
        if (float_bits(baseline) > float_bits(limit))
            baseline = limit;
        if (current < baseline) {
            /* Put back 100% of the loss since the previous frame. */
            write_float(hunter + PL_STAMINA, baseline);
            current = baseline;
        }
    }
    g_stamina_hunter = hunter;
    g_stamina_baseline = current;
    g_stamina_tracked = true;
}

/* Climb chain / climb jump: keep the stamina value from drifting down. */
static void update_climb_stamina(u32 hunter, u32 slot, bool active)
{
    if (!active || slot >= 4u || !hunter) {
        g_climb_stamina_tracked = false;
        return;
    }

    float current = read_float(hunter + PL_STAMINA);
    float limit = read_float(hunter + PL_STAMINA_MAX);
    if (!(limit > 0.0f) || !(current >= 0.0f && current <= limit)) {
        g_climb_stamina_tracked = false;
        return;
    }

    if (g_climb_stamina_tracked && hunter == g_climb_stamina_hunter) {
        float baseline = g_climb_stamina_baseline;
        if (float_bits(baseline) > float_bits(limit))
            baseline = limit;
        if (current < baseline) {
            write_float(hunter + PL_STAMINA, baseline);
            current = baseline;
        }
    }
    g_climb_stamina_hunter = hunter;
    g_climb_stamina_baseline = current;
    g_climb_stamina_tracked = true;
}

/*
 * Derive every sprint-chain speed from the one Forge-menu movement value.
 * 100% is vanilla for all of them, 200% (default) reproduces the current
 * tuning exactly, and other values continue linearly:
 *   animation = 1.0 + 0.2 * (move - 1)    (2.0 -> 1.2, 2.5 -> 1.3)
 *   village   = 1.0 + 0.5 * (move - 1)    (2.0 -> 1.5)
 *   dune air  = 1.0 + (2/3) * (move - 1)  (2.0 -> 5/3)
 * Step-down uses the same target as the flat sprint of its mode.  Climbing
 * is a separate system and stays fixed (3x jump, original animation).
 */
static void update_derived_speeds(void)
{
    if (g_move_percent < MOVE_INPUT_MIN)
        g_move_percent = MOVE_INPUT_MIN;
    if (g_move_percent > MOVE_INPUT_MAX)
        g_move_percent = MOVE_INPUT_MAX;
    float move = (float)g_move_percent * 0.01f;
    float t = (move - 1.0f) / (SPRINT_MULTIPLIER - 1.0f);
    g_move_multiplier = move;
    g_anim_multiplier = 1.0f + (ANIMATION_RATE_MULTIPLIER - 1.0f) * t;
    g_village_target = 1.0f + (VILLAGE_SPRINT_MULTIPLIER - 1.0f) * t;
    g_air_multiplier = 1.0f + (AIR_SPEED_MULTIPLIER - 1.0f) * t;
}

EXPORT void forge_onLoad(ForgePluginInfo *p)
{
    if (!p)
        return;
    p->major = 2;
    p->minor = 0;
    p->patch = 0;
    const char *name = "SprintBoost (R, sheathed, undetected)";
    u32 i = 0;
    for (; i + 1u < (u32)sizeof(p->name) && name[i]; i++)
        p->name[i] = name[i];
    p->name[i] = 0;
}

EXPORT void forge_onInit(void)
{
    g_main = forge_mem_getMainTextAddr();
    if (!g_main) {
        forge_log(LOG_ERROR, "[sprint-boost] main text address is 0: not installed");
        return;
    }

    /*
     * Never hook at startup: on this runtime a startup hook on SetMotionRate
     * breaks loading a save.  The hook is installed from forge_onUpdate only
     * after a real local hunter in quest or village mode has been found.
     */
    forge_log(LOG_INFO,
              "[sprint-boost] armed: will install rate0 main+0x%x + rate1 main+0x%x + motion main+0x%x hooks after entering quest/village; move x%.2f, village x%.2f, animation x%.2f, air x%.2f, climbjump x%.2f",
              OFF_SET_MOTION_RATE, OFF_SET_MOTION_RATE2, OFF_MOTION_UPDATE,
              (double)g_move_multiplier, (double)g_village_target,
              (double)g_anim_multiplier,
              (double)g_air_multiplier,
              (double)CLIMB_JUMP_DISTANCE_MULTIPLIER);
}

EXPORT void forge_onUpdate(float dt)
{
    (void)dt;
    if (!g_main || g_hook_failed)
        return;

    if (!g_update_seen) {
        g_update_seen = true;
        forge_log(LOG_INFO, "[sprint-boost] control loop running (forge_onUpdate reached)");
    }

    if (!g_rate_hooked) {
        u32 wait_slot = local_slot();
        u32 wait_hunter = local_hunter();
        u32 wait_mode = wait_hunter ? read32(wait_hunter + PL_MODE) : 0xFFFFFFFFu;
        u32 wait_local = wait_hunter ? read32(wait_hunter + PL_LOCAL_FLAG) : 0u;
        bool can_install = wait_hunter != 0u && wait_slot < 4u &&
                           (wait_mode == 0u || wait_mode == 1u);
        g_preinstall_frames++;
        if (!can_install) {
            if (g_preinstall_frames == 1u || (g_preinstall_frames % 600u) == 0u) {
                forge_log(LOG_INFO,
                          "[sprint-boost] waiting for local quest/village hunter before hooking: slot=%u hunter=%08x mode=%u (0x%x) local_flag=%08x",
                          wait_slot, wait_hunter, wait_mode, wait_mode, wait_local);
            }
            return;
        }

        /*
         * Deliberately do NOT require local_flag bit 0 here: it is not set on
         * every quest hunter on the affected Android build.  The slot-derived
         * pointer plus mode == 0 inside a live quest is the install gate.
         */
        u32 target = g_main + OFF_SET_MOTION_RATE;
        u32 original = 0;
        forge_hook_create(&g_rate_hook, target, (u32)(uintptr_t)&motion_rate_detour, &original);
        u32 target2 = g_main + OFF_SET_MOTION_RATE2;
        u32 original2 = 0;
        forge_hook_create(&g_rate2_hook, target2, (u32)(uintptr_t)&motion_rate2_detour, &original2);
        u32 motion_target = g_main + OFF_MOTION_UPDATE;
        u32 motion_original = 0;
        forge_hook_create(&g_motion_hook, motion_target, (u32)(uintptr_t)&motion_update_detour, &motion_original);
        g_rate_hooked = g_rate_hook.original != 0u && g_rate2_hook.original != 0u &&
                        g_motion_hook.original != 0u;
        if (!g_rate_hooked) {
            g_hook_failed = true;
            forge_log(LOG_ERROR,
                      "[sprint-boost] hook failed: rate0 main+0x%x runtime 0x%08x orig=%08x, rate1 main+0x%x runtime 0x%08x orig=%08x, motion main+0x%x runtime 0x%08x orig=%08x: not installed",
                      OFF_SET_MOTION_RATE, target, original,
                      OFF_SET_MOTION_RATE2, target2, original2,
                      OFF_MOTION_UPDATE, motion_target, motion_original);
            return;
        }
        forge_log(LOG_INFO,
                  "[sprint-boost] installed for quest/village: rate0 main+0x%x orig 0x%08x, rate1 main+0x%x orig 0x%08x, motion main+0x%x orig 0x%08x, move x%.2f, village x%.2f, animation x%.2f, air x%.2f, climbjump x%.2f",
                  OFF_SET_MOTION_RATE, original, OFF_SET_MOTION_RATE2, original2,
                  OFF_MOTION_UPDATE, motion_original,
                  (double)g_move_multiplier, (double)g_village_target,
                  (double)g_anim_multiplier,
                  (double)g_air_multiplier,
                  (double)CLIMB_JUMP_DISTANCE_MULTIPLIER);
    }
    if (!g_rate_hook.original || !g_rate2_hook.original || !g_motion_hook.original)
        return;

    u32 slot = local_slot();
    u32 hunter = local_hunter();
    u32 mode = hunter ? read32(hunter + PL_MODE) : 0xFFFFFFFFu;
    bool in_quest = hunter != 0u && slot < 4u && mode == 0u;
    bool in_village = hunter != 0u && slot < 4u && mode == 1u;
    bool hunter_ready = in_quest || in_village;
    g_sprint_target = in_village ? g_village_target : g_move_multiplier;
    bool monster_aware = false;
    if (hunter_ready) {
        if (in_quest) {
            scan_large_monsters(hunter, slot);
            monster_aware = g_diag_notice > 0u || g_diag_aggro > 0;
        } else {
            g_diag_monsters = 0;
            g_diag_aware_netid = 0;
            g_diag_aggro = 0;
            g_diag_notice = 0;
        }
    }
    int core_deny = deny_reason(hunter, slot, monster_aware);
    u16 act_group = hunter ? read16(hunter + PL_ACT_GROUP) : 0u;
    u16 act_no = hunter ? read16(hunter + PL_ACT_NO) : 0u;
    bool is_sprint = action_is_sprint(act_group, act_no);
    bool is_follow = action_is_follow(act_group, act_no);
    bool is_air = action_is_air(act_group, act_no);
    bool is_step_down = action_is_step_down(act_group, act_no);
    bool is_climb_context = action_is_climb_context(act_group, act_no);
    bool is_climb_motion = action_is_climb_motion(act_group, act_no);
    bool is_climb_jump = action_is_climb_jump(act_group, act_no);
    /*
     * Climbing is enhanced while out of combat only: no R hold and no
     * sheathe check here (the climb action itself is the wall state).
     */
    bool climb_gate_open = in_quest && !monster_aware;

    if (core_deny == DENY_NONE) {
        if (is_sprint) {
            g_momentum = true;
            g_momentum_frames = 0u;
        } else if (g_momentum && is_follow) {
            if (g_momentum_frames < MOMENTUM_MAX_FRAMES) {
                g_momentum_frames++;
            } else {
                g_momentum = false;
            }
        } else {
            g_momentum = false;
        }
    } else {
        g_momentum = false;
    }
    bool eligible = hunter_ready && action_is_boosted(act_group, act_no);
    bool active = core_deny == DENY_NONE && g_momentum && eligible;
    int deny = active ? DENY_NONE
                      : (core_deny != DENY_NONE ? core_deny : DENY_NOT_SPRINTING);

    /*
     * Climbing only checks quest + out-of-combat; it does not require R.
     * Require a B press to arm the fast-climb/jump displacement boost, so
     * ordinary climbing is never fast even if the game reuses a fast action
     * state during ordinary movement.  Once B has started a fast-climb state,
     * keep the latch for as long as that state continues (a quick tap still
     * covers the whole jump).
     */
    bool b_down = forge_input_isDown(NpadButton_B) != 0;
    if (!climb_gate_open || !is_climb_context) {
        g_climb_b_latch = false;
        g_climb_burst_frames = 0u;
    } else {
        /*
         * The game only exposes distinct jump actions (2a/2c) for the upward
         * jump.  Horizontal/down B does not change the action number, so give
         * every fresh B press a short synthetic jump burst over the current
         * climb motion.  A held B does not re-arm until released.
         */
        if (b_down && !g_climb_b_latch)
            g_climb_burst_frames = CLIMB_BURST_FRAMES;
        if (b_down)
            g_climb_b_latch = true;
        else if (!is_climb_jump)
            g_climb_b_latch = false;
    }
    bool climb_jump_active = climb_gate_open && is_climb_jump &&
                             g_climb_b_latch;
    bool jump_state_boost = is_climb_jump && g_climb_b_latch;
    bool burst_boost = g_climb_burst_frames > 0u && is_climb_motion;
    bool climb_boost_active = climb_gate_open &&
                              (jump_state_boost || burst_boost);

    /* Log only state changes, so playing does not flood log.txt. */
    if (!g_have_state || active != g_active || hunter != g_active_hunter) {
        if (active) {
            forge_log(LOG_INFO,
                      "[sprint-boost] ON: hunter=%08x slot=%u action=%04x:%04x area=%u large_monsters=%u -> move x%.2f, animation x%.2f, stamina free",
                      hunter, slot, act_group, act_no,
                      read8(hunter + PL_AREA), g_diag_monsters,
                      (double)g_sprint_target, (double)g_anim_multiplier);
        } else if (g_have_state && g_active) {
            forge_log(LOG_INFO,
                      "[sprint-boost] OFF: %s (action=%04x:%04x area=%u large_monsters=%u aware_id=%u aggro=%d notice=%u)",
                      deny_name(deny),
                      act_group, act_no,
                      hunter ? read8(hunter + PL_AREA) : 0u,
                      g_diag_monsters, g_diag_aware_netid, (int)g_diag_aggro, g_diag_notice);
        } else if (!g_have_state) {
            forge_log(LOG_INFO, "[sprint-boost] waiting for an undetected sheathed sprint with R held (state: %s)",
                      deny_name(deny));
        }
        g_have_state = true;
    }

    if (climb_jump_active && (!g_jump_was_active || g_jump_was_hunter != hunter)) {
        forge_log(LOG_INFO,
                  "[sprint-boost] JUMP ON: hunter=%08x slot=%u action=%04x:%04x area=%u large_monsters=%u -> jump distance x%.1f, animation x%.1f, stamina free",
                  hunter, slot, act_group, act_no,
                  read8(hunter + PL_AREA), g_diag_monsters,
                  (double)CLIMB_JUMP_DISTANCE_MULTIPLIER, 1.0);
    } else if (!climb_jump_active && g_jump_was_active) {
        forge_log(LOG_INFO,
                  "[sprint-boost] JUMP OFF: action=%04x:%04x area=%u large_monsters=%u aware_id=%u aggro=%d notice=%u",
                  act_group, act_no, hunter ? read8(hunter + PL_AREA) : 0u,
                  g_diag_monsters, g_diag_aware_netid, (int)g_diag_aggro, g_diag_notice);
    }
    g_jump_was_active = climb_jump_active;
    g_jump_was_hunter = climb_jump_active ? hunter : 0u;
    g_quest_hunter = hunter_ready ? hunter : 0u;
    g_quest_ready = hunter_ready;
    g_active = active;
    g_active_hunter = active ? hunter : 0u;

    /*
     * Low-rate instrumentation while the main sprint is boosted.  Emitted
     * from the per-frame control loop (not from SetMotionRate, which the game
     * may not call again while the same motion keeps playing), so it also
     * shows the motion clock and position once per ~0.5 s on slopes.
     */
    if (active && is_sprint) {
        g_trace_counter++;
        if (g_trace_counter >= 30u) {
            g_trace_counter = 0u;
            u32 motion_count = read32(hunter + 0x4A4u);
            u32 m0 = 0xFFFFu, m1 = 0xFFFFu, m2 = 0xFFFFu, m3 = 0xFFFFu;
            if (motion_count > 0u) m0 = read16(hunter + 0x4B4u);
            if (motion_count > 1u) m1 = read16(hunter + 0x4B4u + 0x140u);
            if (motion_count > 2u) m2 = read16(hunter + 0x4B4u + 0x280u);
            if (motion_count > 3u) m3 = read16(hunter + 0x4B4u + 0x3C0u);
            forge_log(LOG_INFO,
                      "[sprint-boost] trace: action=%04x:%04x base0=%08x base1=%08x rate0=%08x rate1=%08x f4f0=%08x f4f4=%08x f4fc=%08x f500=%08x f504=%08x f630=%08x f634=%08x f63c=%08x f640=%08x f644=%08x motions=%u m0=%u m1=%u m2=%u m3=%u pos=%.3f,%.3f,%.3f",
                      act_group, act_no,
                      read32(hunter + 0x14B0u), read32(hunter + 0x14B4u),
                      read32(hunter + 0x50Cu), read32(hunter + 0x64Cu),
                      read32(hunter + 0x4F0u), read32(hunter + 0x4F4u),
                      read32(hunter + 0x4FCu), read32(hunter + 0x500u),
                      read32(hunter + 0x504u),
                      read32(hunter + 0x630u), read32(hunter + 0x634u),
                      read32(hunter + 0x63Cu), read32(hunter + 0x640u),
                      read32(hunter + 0x644u),
                      motion_count, m0, m1, m2, m3,
                      (double)read_float(hunter + 0x40u),
                      (double)read_float(hunter + 0x44u),
                      (double)read_float(hunter + 0x48u));
        }
    } else {
        g_trace_counter = 0u;
    }

    /*
     * Airborne forward travel is driven by the jump velocity integrator, not
     * by the root-motion hook used on the ground.  Scale the horizontal
     * displacement observed between frames here while the air state is active.
     */
    if (active && is_air) {
        float cx = read_float(hunter + 0x40u);
        float cz = read_float(hunter + 0x48u);
        if (g_air_tracked && g_air_hunter == hunter) {
            float dx = cx - g_air_prev_x;
            float dz = cz - g_air_prev_z;
            if (dx > -200.0f && dx < 200.0f && dz > -200.0f && dz < 200.0f) {
/* Air velocity is independent of the 1.2x animation clock. */
                cx = g_air_prev_x + dx * g_air_multiplier;
                cz = g_air_prev_z + dz * g_air_multiplier;
                write_float(hunter + 0x40u, cx);
                write_float(hunter + 0x48u, cz);
            }
        }
        g_air_tracked = true;
        g_air_hunter = hunter;
        g_air_prev_x = cx;
        g_air_prev_z = cz;
    } else {
        g_air_tracked = false;
    }

    /*
     * Step-down states (the stairs transitions seen in the device logs) do
     * not use the normal ground root-motion evaluator.  Scale their horizontal
     * delta here at the same full multiplier as flat-ground sprinting.
     */
    if (active && is_step_down) {
        float sx = read_float(hunter + 0x40u);
        float sz = read_float(hunter + 0x48u);
        if (g_step_tracked && g_step_hunter == hunter) {
            float dx = sx - g_step_prev_x;
            float dz = sz - g_step_prev_z;
            if (dx > -200.0f && dx < 200.0f && dz > -200.0f && dz < 200.0f) {
                sx = g_step_prev_x + dx * g_sprint_target;
                sz = g_step_prev_z + dz * g_sprint_target;
                write_float(hunter + 0x40u, sx);
                write_float(hunter + 0x48u, sz);
            }
        }
        g_step_tracked = true;
        g_step_hunter = hunter;
        g_step_prev_x = sx;
        g_step_prev_z = sz;
    } else {
        g_step_tracked = false;
    }

    /*
     * Climb: keep the previous position while in any climb context.  Vertical
     * B jump/burst vertical movement uses 3x; horizontal climb movement stays
     * original speed.  The direction is classified from the frame delta
     * itself, so it does not depend on guessing action numbers.
     * The animation rate is untouched; 69/8c edge transitions and the outward
     * wall leap keep their original paths.
     */
    bool climb_tracking = climb_gate_open && is_climb_context;
    if (climb_tracking) {
        float cx = read_float(hunter + 0x40u);
        float cy = read_float(hunter + 0x44u);
        float cz = read_float(hunter + 0x48u);
        if (g_climb_jump_tracked && g_climb_track_hunter == hunter && climb_boost_active) {
            float dx = cx - g_climb_jump_prev_x;
            float dy = cy - g_climb_jump_prev_y;
            float dz = cz - g_climb_jump_prev_z;
            if (dx > -200.0f && dx < 200.0f &&
                dy > -200.0f && dy < 200.0f &&
                dz > -200.0f && dz < 200.0f) {
                float ax = dx < 0.0f ? -dx : dx;
                float ay = dy < 0.0f ? -dy : dy;
                float az = dz < 0.0f ? -dz : dz;
                bool horizontal_motion = (ax + az) > 0.01f &&
                                         (ax + az) > ay * 1.5f;
                if (horizontal_motion) {
                    /* Horizontal: no scaling at all, keep original speed. */
                    climb_boost_active = false;
                } else {
                    /* Vertical B jump/burst: 3x in all axes. */
                    cx = g_climb_jump_prev_x + dx * CLIMB_JUMP_DISTANCE_MULTIPLIER;
                    cy = g_climb_jump_prev_y + dy * CLIMB_JUMP_DISTANCE_MULTIPLIER;
                    cz = g_climb_jump_prev_z + dz * CLIMB_JUMP_DISTANCE_MULTIPLIER;
                    write_float(hunter + 0x40u, cx);
                    write_float(hunter + 0x44u, cy);
                    write_float(hunter + 0x48u, cz);
                    climb_boost_active = true;
                }
            }
        }
        g_climb_jump_tracked = true;
        g_climb_track_hunter = hunter;
        g_climb_jump_prev_x = cx;
        g_climb_jump_prev_y = cy;
        g_climb_jump_prev_z = cz;
    } else {
        g_climb_jump_tracked = false;
    }

    if (climb_jump_active) {
        if (g_jump_trace_counter == 0u || (g_jump_trace_counter % 6u) == 0u) {
            forge_log(LOG_INFO,
                      "[sprint-boost] jumptrace: action=%04x:%04x pos=%.3f,%.3f,%.3f stamina=%.1f",
                      act_group, act_no,
                      (double)read_float(hunter + 0x40u),
                      (double)read_float(hunter + 0x44u),
                      (double)read_float(hunter + 0x48u),
                      (double)read_float(hunter + PL_STAMINA));
        }
        g_jump_trace_counter++;
    } else {
        g_jump_trace_counter = 0u;
    }

    /* Low-rate diagnostic while a quest hunter exists (about every 5 s at 60 fps). */
    if (hunter_ready) {
        g_diag_frames++;
        if (g_diag_frames == 1u || (g_diag_frames % 300u) == 0u) {
            forge_log(LOG_INFO,
                      "[sprint-boost] diag: hunter=%08x slot=%u mode=%u local_flag=%08x drawn=%u action=%04x:%04x R=%u large=%u aware_id=%u aggro=%d notice=%u -> active=%u (%s) jump=%u climbboost=%u",
                      hunter, slot, read32(hunter + PL_MODE), read32(hunter + PL_LOCAL_FLAG),
                      read8(hunter + PL_DRAWN),
                      read16(hunter + PL_ACT_GROUP), read16(hunter + PL_ACT_NO),
                      forge_input_isDown(NpadButton_R) ? 1u : 0u,
                      g_diag_monsters, g_diag_aware_netid, (int)g_diag_aggro, g_diag_notice,
                      active ? 1u : 0u, deny_name(deny),
                      climb_jump_active ? 1u : 0u,
                      climb_boost_active ? 1u : 0u);
        }
    } else {
        g_diag_frames = 0;
    }

    /*
     * Diagnostic list of climb action changes, independent of R and sheathe.
     * This identifies the exact climb-jump act on device without per-frame spam.
     */
    if (hunter_ready && is_climb_context) {
        u32 watch_key = ((u32)act_group << 16) | act_no;
        if (!g_watch_valid || g_watch_hunter != hunter || watch_key != g_watch_last_action) {
            forge_log(LOG_INFO,
                      "[sprint-boost] climbwatch: action=%04x:%04x area=%u chain=%u jump=%u boost=%u B=%u burst=%u pos=%.3f,%.3f,%.3f stamina=%.1f",
                      act_group, act_no, read8(hunter + PL_AREA),
                      is_climb_context ? 1u : 0u, is_climb_jump ? 1u : 0u,
                      climb_boost_active ? 1u : 0u, b_down ? 1u : 0u,
                      g_climb_burst_frames,
                      (double)read_float(hunter + 0x40u),
                      (double)read_float(hunter + 0x44u),
                      (double)read_float(hunter + 0x48u),
                      (double)read_float(hunter + PL_STAMINA));
            g_watch_valid = true;
            g_watch_hunter = hunter;
            g_watch_last_action = watch_key;
        }
    } else {
        g_watch_valid = false;
    }

    bool rate_state = hunter_ready && action_is_boosted(act_group, act_no);
    bool speed_changed = g_move_percent != g_move_applied_percent;
    if (speed_changed)
        g_move_applied_percent = g_move_percent;

    if (!rate_state) {
        /* The next sprint will establish a fresh base rate. */
        g_rate_tracked = false;
        g_rate_scaled = false;
        g_rate2_tracked = false;
        g_rate2_scaled = false;
    } else {
        if (g_rate_tracked && g_rate_hunter == hunter) {
            /*
             * The game may not call SetMotionRate again while a motion keeps
             * playing, so apply a gate change here with the game's last base rate.
             */
            if (active != g_rate_scaled || (active && speed_changed)) {
                if (active)
                    call_motion_rate_scaled(hunter, g_rate_base, action_is_sprint(act_group, act_no));
                else
                    call_motion_rate_plain(hunter, g_rate_base);
                g_rate_scaled = active;
            }
        }
        if (g_rate2_tracked && g_rate2_hunter == hunter) {
            /*
             * Slot 1 (the slope-corrective layer) must be gated with the same
             * active state; otherwise it would stay at the boosted rate after
             * a monster notices the hunter while the sprint continues.
             */
            if (active != g_rate2_scaled || (active && speed_changed)) {
                if (active)
                    call_motion_rate2_scaled(hunter, g_rate2_base);
                else
                    call_motion_rate2_plain(hunter, g_rate2_base);
                g_rate2_scaled = active;
            }
        }
    }

    update_boosted_sprint_stamina(hunter, slot, active);
    update_climb_stamina(hunter, slot,
                         climb_gate_open && is_climb_context);
    if (g_climb_burst_frames > 0u)
        g_climb_burst_frames--;
}

/*
 * Forge's "Plugin UI" section calls this every frame while it is expanded.
 * The slider is kept in percent so the cimgui bridge needs only integer
 * arguments (see the extern declarations at the top).
 */
EXPORT void forge_onImGuiRender(void)
{
    int before = g_move_percent;
    int slider_before = g_move_slider_percent;

    igSpacing();
    igTextUnformatted("SprintBoost - movement speed", 0);
    igSliderInt("Movement speed", &g_move_slider_percent,
                MOVE_SLIDER_MIN, MOVE_SLIDER_MAX, "%d%%", 0);
    if (g_move_slider_percent != slider_before) {
        /* The slider was dragged: it becomes the authoritative value. */
        g_move_percent = g_move_slider_percent;
    } else if (g_move_slider_percent != g_move_percent) {
        /* A value typed in the input box outside the slider range: keep the thumb in range. */
        int shown = g_move_percent;
        if (shown < MOVE_SLIDER_MIN)
            shown = MOVE_SLIDER_MIN;
        if (shown > MOVE_SLIDER_MAX)
            shown = MOVE_SLIDER_MAX;
        g_move_slider_percent = shown;
    }
    igInputInt("Custom speed (%)", &g_move_percent, 0, 0, 0);
    igTextUnformatted("Slider: 100% - 500%. Input: 100% - 1000%.", 0);
    igTextUnformatted("200% = x2.0 sprint movement (default).", 0);
    igTextUnformatted("Animation follows: 200% -> x1.2, 250% -> x1.3.", 0);
    igTextUnformatted("Village and dune-crest speeds also follow automatically.", 0);
    igTextUnformatted("Climb jump stays x3 (not affected).", 0);
    igTextUnformatted("Resets to 200% when the game restarts.", 0);

    if (g_move_percent != before) {
        update_derived_speeds();
        forge_log(LOG_INFO,
                  "[sprint-boost] movement speed set to %d%% (move x%.2f, animation x%.2f, village x%.2f, air x%.2f)",
                  g_move_percent, (double)g_move_multiplier, (double)g_anim_multiplier,
                  (double)g_village_target, (double)g_air_multiplier);
    }
}
