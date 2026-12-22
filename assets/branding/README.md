# Project Slipstream branding

`slipstream-logo.png` is the project's mark (a silver and red "PS"), 512x512, made from
a 135x100 picture supplied by the user: a square around the mark, the background
above and below filled by mirroring. Being scaled up from about 110 pixels, it is
soft at large sizes; replace it with a larger original when there is one. It
replaced the artwork inherited from upstream (Project Tourline 5's "PT5" logo).

`slipstream.ico` contains 16, 20, 24, 32, 40, 48, 64, 128 and 256 pixel versions for
Windows Explorer, the title bar, taskbar and Alt+Tab. Each is a PNG image inside the ICO.

The executable embeds the icon and project metadata through `src/slipstream.rc.in`.
The game window loads the same resource at startup; `GT6_WINDOW_ICON=0`
disables that window override. No external image is needed at run time.

To regenerate the ICO after replacing the source PNG, run
`python scripts/make_app_icon.py` with Pillow installed. Normal builds use the
checked-in ICO directly.
