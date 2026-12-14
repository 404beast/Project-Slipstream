# Project Slipstream branding

`slipstream-logo.png` is still the artwork inherited from upstream (Project
Tourline 5's "PT5" logo); only the file name changed. Replace it before any release.
`slipstream.ico` contains 16, 20, 24, 32, 40, 48, 64, 128 and 256 pixel versions for
Windows Explorer, the title bar, taskbar and Alt+Tab. The artwork, colours and
black background are preserved.

The executable embeds the icon and project metadata through `src/slipstream.rc.in`.
The game window loads the same resource at startup; `GT6_WINDOW_ICON=0`
disables that window override. No external image is needed at run time.

To regenerate the ICO after replacing the source PNG, run
`python scripts/make_app_icon.py` with Pillow installed. Normal builds use the
checked-in ICO directly.
