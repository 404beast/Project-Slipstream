**Download `Project-Slipstream-Setup-*.exe` below and run it.** It installs for your Windows account only, without administrator rights.

It contains **no game**. You need your own copy of the supported game (US disc, BCUS98296, version 01.00) as an `.iso` or an extracted folder. The launcher checks it, then your PC builds the game from it once.

### New in 0.2.1

- **Fixed: the game froze after a number of races** or license tests in one session.
- **Fixed: the opening movie could stop partway**, and the menu then only came after pressing X.
- **Keyboard:** the throttle no longer stays down after its key is let go, and steering acts at once.
- **Fixed:** small copies of the picture over the scene when a car throws up dust or smoke.
- **Controller:** the menu cursor on My Home no longer disappears.
- **Shaders:** about half as many are built during a race on a track you have driven before, also after you change antialiasing. Short pauses while a race loads are still there.
- **Online play, still experimental:** races and voice are encrypted between players when the server uses `https://`, and the game's ports only listen to players and the server. Not yet tried in a race over the internet.

**Updating:** run the new setup over the old one, then choose **Build the game** again. Your saves and settings stay.

### New in 0.2.0

- **Faster races.** On the test PC (Ryzen 7 5700X, RTX 3070) most 1080p races went from about 35-46 to about 55-60 frames per second; 60 is the game's limit. That build uses a recorded profile that cannot be shared, so yours may be slower.
- **No Visual Studio needed** to build the game.
- **Better picture:** sharper textures and car reflections, contact shadows, 21:9 screens. Fixed: soft or smeared race frames, flickering tree shadows, coloured blocks on dashboards.
- **Fixed:** a graphics card hang at the start of a race.
- **Mouse, keyboard and controller** work better in the menus, and the pointer no longer shows a clock while nothing loads.
- **Online play, experimental and off by default:** lobbies and races through servers that players run. There is no public server with this release; [how to host or join one](https://github.com/404beast/Project-Slipstream/blob/main/docs/ONLINE.md). It never contacts the original servers. So far only tried between two games on one PC. Known fault: opening Quick Match can show a message about free disk space; it does not mean your disk is full, and Quick Match goes on.

### Good to know

- Windows 10 or 11, 64-bit, Direct3D 12 graphics card; 16 GB of memory recommended
- The build needs no Visual Studio. It shows the free tools it uses and their terms, and asks before downloading them (about 650 MB) from their publishers into a folder of their own. You can delete that folder afterwards.
- The setup program is not code-signed, so Windows SmartScreen may warn about an unknown publisher. The `.sha256` file lets you check your download.
- Pre-alpha: expect faults and slowdowns.

An unofficial fan project, not affiliated with or endorsed by Sony Interactive Entertainment or Polyphony Digital.
