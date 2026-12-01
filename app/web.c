/* SPDX-License-Identifier: MIT
 * Simulator-only view of upstream's actual USB master/stem buffer. */
__attribute__((used, visibility("default"))) uint32_t web_usb_channels(void) { return FM1B_UAC_CH; }
__attribute__((used, visibility("default"))) uint32_t web_usb_frames(void) { return APP_BLOCK; }
__attribute__((used, visibility("default"))) int16_t *web_usb_audio(void) { return &usb_ch[0][0]; }
