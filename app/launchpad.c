/* SPDX-License-Identifier: MIT
 * Original Beets 8x8 Monome layout, one voice at a time. Mini/Pro MK3
 * differ only in their SysEx model ID and USB MIDI cable. */
#include "plat.h"
#include "launchpad.h"
#include "midi_control.h"
#include "midi_clock.h"
#include "telemetry_stream.h"
#include "dsp/engine.h"

static int profile, deck, shift, slices, saved_slice, mute_held;
static int reverse[2], stutter[2], host, setup, leaving;
static uint8_t sent[100];
static uint32_t last_draw, lease, link, leave_at;
static int contains(const char *text, const char *word)
{
    for (; *text; text++) {
        const char *a = text, *b = word;
        while (*a && *a == *b) { a++; b++; }
        if (!*b) return 1;
    }
    return 0;
}
static void release(void)
{
    shift = slices = mute_held = 0; saved_slice = -1;
    reverse[0] = reverse[1] = stutter[0] = stutter[1] = 0;
}
static void select_profile(int value)
{
    profile = value; release(); setup = 0;
    for (unsigned i = 0; i < sizeof sent; i++) sent[i] = 255;
}
void beets_launchpad_init(void)
{
    select_profile(0); deck = host = leaving = 0; last_draw = lease = link = leave_at = 0;
}
int beets_launchpad_reverse(int lane) { return reverse[lane]; }
int beets_launchpad_stutter(int lane) { return stutter[lane]; }
/* Call under the engine lock, or from the audio callback. */
static int key(uint32_t packet)
{
    unsigned status = packet >> 8 & 240u, note = packet >> 16 & 127u;
    int on = status != 0x80u && (packet >> 24 & 127u) != 0;
    int x = (int)(note % 10u) - 1, y = 8 - (int)(note / 10u);
    BeetsState s; BeetsLaneState *l;
    if (status != 0x90u && status != 0x80u && status != 0xb0u) return 0;
    engine_snapshot(&s); l = &s.lane[deck];
    if (note == 89 || note == 79) {
        if (on) { release(); deck = note == 79; beets_control_focus = deck; }
    } else if (note == 69 && on) beets_clock_play(!s.playing);
    else if (note == 59 && on) engine_bypass(deck, !l->bypass);
    else if (note == 49 && on) engine_range(deck, 0, 7);
    else if (note == 39 && on) engine_trigger(deck, l->first);
    else if (note == 29) reverse[deck] = on;
    else if (note == 19) stutter[deck] = on;
    else if (x < 0 || x > 7 || y < 0 || y > 7) return 0;
    else if (y == 2 && x == 0) shift = on;
    else if (y == 2 && x == 7 && on) engine_auto(deck, !l->auto_next);
    else if (y == 7 && x == 7) {
        if (!on && mute_held) engine_mute(deck, !l->muted);
        mute_held = on;
    } else if (y == 0) {
        if (!on) slices &= ~(1 << x);
        else if (shift) engine_masks(deck, l->slice_mask ^ (1u << x), l->loop_mask);
        else {
            int first = -1, last = -1, count = 0;
            slices |= 1 << x;
            for (int i = 0; i < 8; i++) if (slices >> i & 1) {
                if (first < 0) first = i;
                last = i; count++;
            }
            if (count == 2) engine_range(deck, first, last);
            if (count == 1 && saved_slice >= 0) {
                if (saved_slice == x) engine_range(deck, x, x);
                saved_slice = -1;
            } else saved_slice = count == 1 ? x : -1;
        }
    } else if ((y == 1 || (y == 2 && (x == 5 || x == 6))) && on) {
        int loop = y == 1 ? x : x + 3; /* Spare cells: Amen 1/2. */
        if (shift) {
            if (loop != l->loop) engine_masks(deck, l->slice_mask, l->loop_mask ^ (1u << loop));
        } else engine_loop(deck, loop);
    } else if (y >= 3 && x < 5 && on) engine_probability(deck, x, (7 - y) * 25);
    return 1;
}
int beets_launchpad_receive(uint32_t packet)
{
    unsigned status = packet >> 8 & 255u;
    if ((status & 15u) != 15u || status >= 0xf0u) return 0;
    /* CC119 is a bridge heartbeat/profile: off, Mini, Pro. A missing bridge
     * releases momentary controls after two seconds, without stopping music. */
    if (status == 0xbfu && (packet >> 16 & 127u) == 119u) {
        int value = (int)(packet >> 24 & 127u);
        if (value <= 2) {
            if (profile != value) select_profile(value);
            lease = plat_ms();
        }
        return 2;
    }
    return profile ? key(packet) : 0;
}
void beets_launchpad_host_toggle(void)
{
    if (host) { leaving = 1; return; }
    uint32_t irq = plat_lock();
    host = 1; select_profile(0);
    plat_unlock(irq);
    plat_usb_host_raw(host);
    plat_usb_host(host);
}
static int send_mode(int on)
{
    unsigned c = profile == 1 ? 0x10u : 0u, model = profile == 1 ? 13u : 14u;
    if (plat_midi_out_room(TO_USB) < 4u) return 0;
    plat_midi_send(c | 4u | 0xf0u << 8 | 0x20u << 24, TO_USB);
    plat_midi_send(c | 4u | 0x29u << 8 | 2u << 16 | model << 24, TO_USB);
    plat_midi_send(c | 7u | 14u << 8 | (unsigned)on << 16 | 0xf7u << 24, TO_USB);
    return 1;
}
static void send_led(unsigned note, unsigned color)
{
    unsigned cable = host && profile == 1 ? 1u : 0u;
    unsigned status = host ? 0x90u : 0x9fu;
    plat_midi_send((cable << 4 | 9u) | status << 8 | note << 16 | color << 24, TO_USB);
}
int beets_launchpad_poll(int focus)
{
    uint32_t now = plat_ms(), packet, irq;
    int changed = 0, mode = plat_usb_host_state();
    if (leaving) {
        if (leaving == 1) {
            if (profile && mode == USBH_CONNECTED && !send_mode(0)) return 0;
            leaving = 2; leave_at = now;
        }
        if (now - leave_at >= 50u) {
            irq = plat_lock(); host = leaving = 0; select_profile(0); plat_unlock(irq);
            plat_usb_host_raw(0); plat_usb_host(0);
        }
        return 0;
    }
    irq = plat_lock();
    if (plat_usb_lost()) { select_profile(0); }
    if (host && mode == USBH_CONNECTED && !profile) {
        const char *name = plat_usb_host_name();
        if (contains(name, "Mini") && contains(name, "MK3")) select_profile(1);
        else if (contains(name, "Pro") && contains(name, "MK3")) select_profile(2);
    }
    if (!host && profile && now - lease >= 2000u) select_profile(0);
    if (beets_control_focus < 0 && deck != focus) { release(); deck = focus; }
    while (plat_usb_host_rx(&packet)) {
        unsigned cable = packet >> 4 & 15u;
        if (profile && cable == (profile == 1 ? 1u : 0u)) {
            if (!beets_clock_receive(packet, PORT_USB, TO_USB, now)) changed |= key(packet);
        }
    }
    plat_unlock(irq);
    if (changed) beets_stream_changed();
    if (!profile || (host && mode != USBH_CONNECTED)) return changed;
    if (host && !setup) {
        if (!send_mode(1)) return changed;
        setup = 1;
    }
    if (now - last_draw < 25u) return changed;
    last_draw = now;
    if (link != plat_midi_out_link()) { link = plat_midi_out_link(); for (unsigned i = 0; i < sizeof sent; i++) sent[i] = 255; }
    BeetsState s; uint8_t colors[100] = {0}; int d, sh;
    irq = plat_lock(); engine_snapshot(&s); d = deck; sh = shift; plat_unlock(irq);
    BeetsLaneState *l = &s.lane[d];
    unsigned base = d ? 45u : 21u;
    for (int x = 0; x < 8; x++) {
        colors[81+x] = l->slice_mask >> x & 1u ? (sh ? base : 1) : 0;
        if (!sh && x >= l->first && x <= l->last) colors[81+x] = base;
        if (!sh && x == (l->queued_slice >= 0 ? l->queued_slice : l->slice)) colors[81+x] = 3;
        colors[71+x] = l->loop_mask >> x & 1u ? 1 : 0;
        if (x == l->loop) colors[71+x] = base;
        if (x == l->queued_loop) colors[71+x] = 13;
    }
    for (int x = 0; x < 5; x++) for (int y = 3; y < 8; y++)
        colors[(8-y)*10+x+1] = l->probability[x] >= (7-y)*25 ? base : 1;
    colors[61] = sh ? 3 : 1; colors[68] = l->auto_next ? base : 1;
    colors[66] = l->loop == 8 ? base : 1; colors[67] = l->loop == 9 ? base : 1;
    colors[18] = l->muted ? 5 : base;
    colors[89] = d == 0 ? 21 : 1; colors[79] = d == 1 ? 45 : 1;
    colors[69] = s.playing ? 21 : 1; colors[59] = l->bypass ? 5 : 1;
    colors[49] = colors[39] = 1;
    colors[29] = l->force_reverse ? 13 : 1; colors[19] = l->force_stutter ? 13 : 1;
    /* Bounded, nonblocking output; unsent differences remain dirty. */
    unsigned budget = 16;
    for (unsigned n = 11; n < 99 && budget; n++) {
        if (n % 10u < 1u || n % 10u > 9u || colors[n] == sent[n]) continue;
        if (plat_midi_out_room(TO_USB) < 4u) break;
        send_led(n, colors[n]); sent[n] = colors[n]; budget--;
    }
    return changed;
}
