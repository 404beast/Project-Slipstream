#pragma once
#include <stdio.h>
#include <windows.h>

/* Opt-in through [debug].export_enabled; =0 in the environment is a kill switch. */
void gt6_debug_init();
void gt6_debug_enable(int on);
bool gt6_debug_enabled();
bool gt6_debug_logs_active();
void gt6_debug_shutdown();
/* Called by the independent profiler thread; records state during a hitch. */
void gt6_debug_watchdog(unsigned frames, double present_age_ms);
void gt6_debug_request(HWND game);
void gt6_debug_open_folder();
/* 0 disabled, 1 ready, 2 busy, 3 saved, -1 failed. */
int gt6_debug_status(char* text, size_t size);

/* Independent, best-effort snapshots: never wait for the renderer or suspend it. */
extern "C" void gt6_debug_snapshot(FILE* out);
/* Process-heap usage (locks the heap for the walk); in reports, and every
 * GT6_HEAP_LOG=<seconds> on stderr. */
void gt6_heap_summary(FILE* f);
extern "C" void gt6_pv_export(FILE* out);
