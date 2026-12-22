/* The keyboard's bindings: which key presses each PS3 button (gt6_keymap.cpp).
 *
 * Sixteen buttons, in the order of Gt6Settings::keys and the glyph table:
 * Cross Circle Square Triangle L1 R1 L2 R2 L3 R3 Start Select Up Down Left
 * Right. They come from the settings file's [keyboard] section, or from
 *   PAD_KEYMAP=cross=Z,circle=X,...   (any subset; key names as in the file)
 * which wins over the file. The F1 page's Keyboard tab rebinds them live.
 * Keys the port itself uses (Escape, F1-F12) cannot be bound.
 */
#pragma once

#include <string>

enum { GT6_KEY_BUTTONS = 16 };

struct Gt6KeyButton {
    const char* key;        /* settings file key and PAD_KEYMAP name: "cross" */
    const wchar_t* label;   /* the settings page's: L"Cross" */
    unsigned pad_bit;       /* CELL_PAD_CTRL_* */
    int default_vk;
};

const Gt6KeyButton& gt6_key_button(int i);

/* A bindable key's name ("Z", "Enter", "Comma"), "None" for 0, nullptr for a
 * key that cannot be bound. Left/right Shift, Ctrl and Alt read as one. */
const char* gt6_key_name(int vk);
/* The virtual-key code for a name (any case), 0 for "None", -1 unknown. */
int gt6_key_from_name(const char* name);
/* The same key with left/right variants folded (VK_LSHIFT -> VK_SHIFT). */
int gt6_key_normalize(int vk);
/* Its Kenney art (assets/glyphs/kenney/keyboard_<stem>.png), nullptr if none. */
const char* gt6_key_art(int vk);

/* The bindings before mouse-and-keyboard play (Z X A S Q W 1 2, Enter, Tab):
 * a settings file holding exactly these gets the new defaults instead, since
 * A, S and W now drive. */
bool gt6_keymap_is_old_default(const int keys[GT6_KEY_BUTTONS]);

/* "cross=Z,circle=X,..." for all sixteen. */
std::string gt6_keymap_format(const int keys[GT6_KEY_BUTTONS]);
/* Sets the entries the string names; false if any part was not understood. */
bool gt6_keymap_parse(const char* s, int keys[GT6_KEY_BUTTONS]);

/* Mouse-and-keyboard play's own keys (gt6_kbm.cpp), beside the sixteen
 * buttons: throttle, brake and steering (in a race; the left stick in menus)
 * and the right stick. In the settings file's [keyboard] section too, and
 *   GT6_KBM_KEYS=throttle=W,brake=S,...   (any subset) over the file. */
enum { GT6_DRIVE_KEYS = 8 };
enum { GT6_DK_THROTTLE, GT6_DK_BRAKE, GT6_DK_STEER_LEFT, GT6_DK_STEER_RIGHT,
       GT6_DK_LOOK_UP, GT6_DK_LOOK_DOWN, GT6_DK_LOOK_LEFT, GT6_DK_LOOK_RIGHT };
struct Gt6DriveKey {
    const char* key;        /* settings file key: "throttle" */
    int default_vk;
};
const Gt6DriveKey& gt6_drive_key(int i);
/* "throttle=W,brake=S,..." for all eight. */
std::string gt6_drivekeys_format(const int keys[GT6_DRIVE_KEYS]);
/* Sets the entries the string names; false if any part was not understood. */
bool gt6_drivekeys_parse(const char* s, int keys[GT6_DRIVE_KEYS]);

/* Into effect: cellPad's table and the keyboard prompts. */
void gt6_keymap_apply_one(int button, int vk);
/* At start-up: the settings' keys, PAD_KEYMAP over them. */
void gt6_keymap_init();
