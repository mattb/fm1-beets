/* SPDX-License-Identifier: MIT */
#pragma once
#include <stdint.h>
void beets_control_init(void);
int beets_control_receive(uint32_t packet);
int beets_control_reverse(int lane);
int beets_control_stutter(int lane);
uint32_t beets_control_master(uint32_t physical);
/* Main-loop-only actions requested by the audio callback. */
extern int beets_control_focus, beets_control_save;
