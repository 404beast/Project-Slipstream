/* Discord status (gt6_discord.cpp). */
#pragma once

enum Gt6DiscordState {
    GT6_DISCORD_START,       /* nothing known yet */
    GT6_DISCORD_HOME,        /* My Home */
    GT6_DISCORD_MENU,        /* any other menu */
    GT6_DISCORD_TRACK,       /* a race is loaded and no menu is up */
    GT6_DISCORD_RACE_MENU    /* a race is loaded, with a menu: the grid, a pause */
};

extern "C" void gt6_start_discord(Gt6DiscordState (*state)(void));
extern "C" void gt6_discord_enable(int on);
