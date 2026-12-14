#pragma once
/* -2 when unavailable; -1 until the saved player-one configuration is available; otherwise 0/1. */
int gt6_modern_controls_state();
bool gt6_modern_controls_pending();
bool gt6_modern_controls_request(int yes);
void gt6_controls_install();
