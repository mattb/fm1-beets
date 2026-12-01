/* SPDX-License-Identifier: MIT
 * Channels 1/2 address A/B. Absolute CC values are safe to resend.
 * Called in the audio context, like the existing engine setters. No IO or allocation. */
#include "midi_control.h"
#include "midi_clock.h"
#include "dsp/engine.h"
static int reverse[2], stutter[2], master, save_held;
int beets_control_focus, beets_control_save;
void beets_control_init(void)
{
    reverse[0] = reverse[1] = stutter[0] = stutter[1] = 0;
    master = 127; save_held = beets_control_save = 0; beets_control_focus = -1;
}
int beets_control_reverse(int lane) { return reverse[lane]; }
int beets_control_stutter(int lane) { return stutter[lane]; }
uint32_t beets_control_master(uint32_t physical) { return (physical * (uint32_t)master + 63u) / 127u; }
int beets_control_receive(uint32_t packet)
{
    unsigned status = packet >> 8 & 255u, key = packet >> 16 & 127u, value = packet >> 24 & 127u;
    unsigned type = status & 240u, channel = status & 15u;
    int lane = (int)channel, on = value >= 64u;
    BeetsState s; BeetsLaneState *l;
    if (channel > 1u) return 0;
    if (type == 0x90u || type == 0x80u) {
        if (key < 36u || key > 43u) return 0;
        if (type == 0x90u && value) engine_trigger(lane, (int)key - 36);
        return 1;
    }
    if (type == 0xc0u) {
        if (key >= BEETS_LOOPS) return 0;
        engine_loop(lane, (int)key); return 1;
    }
    if (type != 0xb0u) return 0;
    engine_snapshot(&s); l = &s.lane[lane];
    if (key >= 20u && key <= 24u) engine_probability(lane, (int)key - 20, (int)(value * 100u + 63u) / 127);
    else if (key >= 40u && key <= 47u) engine_masks(lane, (l->slice_mask & ~(1u << (key - 40u))) | (unsigned)on << (key - 40u), l->loop_mask);
    else if (key >= 50u && key <= 59u) engine_masks(lane, l->slice_mask, (l->loop_mask & ~(1u << (key - 50u))) | (unsigned)on << (key - 50u));
    else switch (key) {
    case 7: master = (int)value; break;
    case 14: engine_range(lane, (int)(value * 8u / 128u), l->last); break;
    case 15: engine_range(lane, l->first, (int)(value * 8u / 128u)); break;
    case 16: if (!beets_clock_external()) engine_tempo(60 + (int)(value * 160u + 63u) / 127); break;
    case 17: engine_blend((int)(value * 100u + 63u) / 127); break;
    case 18: if (!on || !s.playing) beets_clock_play(on); break;
    case 19: beets_control_focus = on; break;
    case 25: engine_mute(lane, on); break;
    case 26: engine_bypass(lane, on); break;
    case 27: engine_auto(lane, on); break;
    case 28: reverse[lane] = on; break;
    case 29: stutter[lane] = on; break;
    case 85: if (!s.playing) { engine_panic(); engine_output_split(on); } break;
    case 86: if (on && !save_held) beets_control_save = 1; save_held = on; break;
    case 87: if (on) { engine_trigger(0, s.lane[0].first); engine_trigger(1, s.lane[1].first); } break;
    case 120: beets_clock_play(0); engine_panic(); reverse[0] = reverse[1] = stutter[0] = stutter[1] = 0; break;
    case 121: reverse[lane] = stutter[lane] = 0; master = 127; break;
    case 123: reverse[lane] = stutter[lane] = 0; break;
    default: return 0;
    }
    engine_force(lane, reverse[lane], stutter[lane]);
    return 1;
}
