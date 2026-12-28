/* Mouse and keyboard play (gt6_kbm.cpp). See there. */
#pragma once

/* After the game window exists: subclass it, hook cellPad, start feeding
 * the mouse. Nothing under GT6_KBM=0. */
void gt6_kbm_start();
bool gt6_kbm_enabled();
int gt6_kbm_screen();   /* 0 nothing seen yet, 1 My Home, 2 another menu, 3 no menu */

/* The game's text boxes (gt6_settings_ui.cpp): whether to show them in the
 * picture (GT6_KBM_OSK), and while one is up, the window's typed characters
 * instead of game input: Enter arrives as '\r', Backspace as 8, Escape as
 * 0x1B, Ctrl+V as 0x16. gt6_kbm_take_char() returns -1 when none waits. */
bool gt6_kbm_typing_wanted();
void gt6_kbm_set_typing(bool on);
int gt6_kbm_take_char();
