/* SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
void beets_launchpad_init(void);
/* Audio context: channel 16, USB only. 1 = control, 2 = heartbeat. No IO. */
int beets_launchpad_receive(uint32_t packet);
/* Main loop: hosted controller IO and cached LED updates. */
int beets_launchpad_poll(int focus);
void beets_launchpad_host_toggle(void);
int beets_launchpad_reverse(int lane);
int beets_launchpad_stutter(int lane);
