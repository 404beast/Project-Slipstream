# Drive the F1 settings page without the desktop keyboard: start the game on a
# scratch settings file with the page open, post keys to the page's window,
# and show what reached the file.
#   scripts\test\settings_test.ps1          page drawn into the game's picture
#                                           (shots are of the game window)
#   scripts\test\settings_test.ps1 -Legacy  the page's own window (GT6_SETTINGS_UI_LEGACY=1)
param([switch]$Legacy, [string]$Exe = '', [string]$Save = '')
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System; using System.Runtime.InteropServices; using System.Text;
public class SetUi {
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
 [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string cls, string title);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
 /* the window of this class that belongs to this process, or none */
 public static IntPtr Own(string cls, int pid) {
  IntPtr h = IntPtr.Zero; uint p;
  while ((h = FindWindowEx(IntPtr.Zero, h, cls, null)) != IntPtr.Zero) { GetWindowThreadProcessId(h, out p); if (p == (uint)pid) return h; }
  return IntPtr.Zero; }
 [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L,T,R,B; } }
'@
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
if (!$Exe) { $Exe = if (Test-Path "$root/build/gt6.exe") { "$root/build/gt6.exe" } else { "$root/build/gt6.exe" } }
$dir = "$root\scratch\settings_t"
New-Item -ItemType Directory -Force $dir | Out-Null
$toml = "$dir\test.toml"
# One game at a time; the keys below go to this run's own process only.
if (Get-Process gt6 -ErrorAction SilentlyContinue) { throw 'a gt6.exe is already running' }
# GT6 rewrites its backup save (BKUP6) when it starts: keep the saves, and put
# back what this run changes.
if (!$Save) { $Save = "$root\gamedata\dev_hdd0\home\00000001\savedata" }
$busy = "$root\scratch\test_active.txt"   # other tests wait while this exists
if (Test-Path $busy) { throw "another test is running ($busy)" }
$keep = "$dir\save_before"
if (Test-Path $keep) { throw "$keep is left from a run that did not finish: compare it with $Save first, then remove it" }
if (Test-Path $Save) { Copy-Item $Save $keep -Recurse }
Set-Content $busy "settings_test"
function put_back_saves {
    if (-not (Test-Path $keep)) { return }
    $n = 0; $top = (Resolve-Path $keep).Path.Length
    foreach ($f in Get-ChildItem $keep -Recurse -File) {
        $to = $Save + $f.FullName.Substring($top)
        if ((Test-Path $to) -and (Get-FileHash $to).Hash -eq (Get-FileHash $f.FullName).Hash) { continue }
        Copy-Item $f.FullName $to -Force; $n++
        if ((Get-FileHash $to).Hash -ne (Get-FileHash $f.FullName).Hash) { throw "could not put back $to; the copy is in $keep" }
    }
    Remove-Item $keep -Recurse
    "saves: $n files put back as they were"
}
if (Test-Path $toml) { Remove-Item $toml }
if ($Legacy) { $env:GT6_SETTINGS_UI_LEGACY = "1" } else { Remove-Item Env:GT6_SETTINGS_UI_LEGACY -ErrorAction SilentlyContinue }
$shotClass = if ($Legacy) { "gt6_settings" } else { "ps3recomp_d3d12" }
$env:GT6_SETTINGS = $toml; $env:GT6_SETTINGS_UI = "1"; $env:PS3_VERBOSE = "0"; $env:FS_HIDE = "grim/file/contents"
Remove-Item Env:GT6_NO_SETTINGS -ErrorAction SilentlyContinue
Remove-Item Env:PS3_HEADLESS -ErrorAction SilentlyContinue
$p = Start-Process -FilePath $Exe -WorkingDirectory $root -PassThru `
    -RedirectStandardOutput "$dir\out.txt" -RedirectStandardError "$dir\err.txt"
function cap($tag) {
    $h = [SetUi]::Own($shotClass, $p.Id)
    if ($h -eq [IntPtr]::Zero) { "no $shotClass window ($tag)"; return }
    $r = New-Object SetUi+RECT; [SetUi]::GetClientRect($h, [ref]$r) | Out-Null
    $bmp = New-Object System.Drawing.Bitmap ([Math]::Max($r.R,16)), ([Math]::Max($r.B,16))
    $g = [System.Drawing.Graphics]::FromImage($bmp); $dc = $g.GetHdc()
    [SetUi]::PrintWindow($h, $dc, 2) | Out-Null; $g.ReleaseHdc($dc); $g.Dispose()
    $bmp.Save("$dir\$tag.png"); $bmp.Dispose()
    "captured $tag (visible=$([SetUi]::IsWindowVisible($h)))"
}
function key($vk, $n = 1) {
    $h = [SetUi]::Own("gt6_settings", $p.Id)
    if ($h -eq [IntPtr]::Zero) { throw "this run's settings page has no window" }
    for ($i = 0; $i -lt $n; $i++) { [SetUi]::PostMessage($h, 0x100, [IntPtr]$vk, [IntPtr]0) | Out-Null; Start-Sleep -Milliseconds 150 }
}
try {
    Start-Sleep -Seconds 15
    cap "open"
    key 0x28 7; key 0x27          # down to Vsync (seven rows below Resolution), right: off
    Start-Sleep -Milliseconds 300; cap "vsync_off"
    key 0x26 7; key 0x27          # up to Resolution, right: 1080
    key 0x28; key 0x27; Start-Sleep -Milliseconds 300   # Aspect ratio: 21:9
    if (-not (Select-String -LiteralPath $toml -Pattern '^aspect = "21:9"$' -Quiet)) { throw 'Aspect ratio setting was not saved' }
    key 0x27                      # back to 16:9
    key 0x28; key 0x27; Start-Sleep -Milliseconds 300   # Window: borderless
    if (-not (Select-String -LiteralPath $toml -Pattern '^window = "borderless"$' -Quiet)) { throw 'Window setting was not saved' }
    key 0x27; key 0x26 2          # back to windowed, up to Resolution
    Start-Sleep -Milliseconds 300; cap "res_1080"
    key 0x22; key 0x28 2; key 0x27   # Page Down to Shaders, down to Preload: In background -> Before start
    Start-Sleep -Milliseconds 300; cap "warmup_before_start"
    if (-not (Select-String -LiteralPath $toml -Pattern '^shader_warmup_before_start = true$' -Quiet) -or
        -not (Select-String -LiteralPath $toml -Pattern '^shader_warmup = true$' -Quiet)) {
        throw 'Before-start shader preload setting was not saved'
    }
    key 0x27                      # Before start -> Off (restart required)
    Start-Sleep -Milliseconds 300; cap "warmup_off"
    if (-not (Select-String -LiteralPath $toml -Pattern '^shader_warmup = false$' -Quiet) -or
        -not (Select-String -LiteralPath $toml -Pattern '^shader_warmup_before_start = false$' -Quiet)) {
        throw 'Startup shader preload setting was not saved'
    }
    key 0x28; key 0x27          # background pipelines: on -> off
    if (-not (Select-String -LiteralPath $toml -Pattern '^pipeline_async = false$' -Quiet)) {
        throw 'Background pipeline setting was not saved'
    }
    cap "pipeline_off"; key 0x27 # restore on
    key 0x28; key 0x27          # race preparation: on -> off
    if (-not (Select-String -LiteralPath $toml -Pattern '^race_preload = false$' -Quiet)) {
        throw 'Race preparation setting was not saved'
    }
    cap "race_preload_off"; key 0x27 # restore on
    key 0x28; key 0x27          # draw while compiling (interpreter): on -> off
    if (-not (Select-String -LiteralPath $toml -Pattern '^shader_interp = false$' -Quiet)) {
        throw 'Draw-while-compiling setting was not saved'
    }
    cap "shader_interp_off"; key 0x27 # restore on
    key 0x28; key 0x25          # compiler: DXC (default) -> FXC (restart required)
    if (-not (Select-String -LiteralPath $toml -Pattern '^shader_compiler = "fxc"$' -Quiet)) {
        throw 'Shader compiler setting was not saved'
    }
    cap 'compiler_fxc'; key 0x27 # restore DXC
    "--- file:"; Get-Content $toml | Select-String "^(resolution|aspect|window|msaa|vsync|shader_cache|shader_warmup|pipeline_async|race_preload|sdl_controllers|keyboard|verbose_log) ="
    key 0x26 5; key 0x0D          # up to Background shader compilation; Enter opens its list
    Start-Sleep -Milliseconds 300; cap "list_open"
    key 0x1B                      # Esc closes the list
    key 0x22                      # Controllers
    key 0x28 5; key 0x27           # down to Trigger response (sixth row): linear -> gentle
    if (-not (Select-String -LiteralPath $toml -Pattern '^trigger_curve = 1$' -Quiet)) { throw 'Trigger response not saved' }
    cap 'controls'; key 0x28; key 0x27   # DualSense fixed resistance: on
    if (-not (Select-String -LiteralPath $toml -Pattern '^adaptive_triggers = true$' -Quiet)) { throw 'Adaptive triggers not saved' }
    key 0x27; key 0x28 2; key 0x27 # off again; past Xbox trigger rumble to SDL controller vibration: on
    if (-not (Select-String -LiteralPath $toml -Pattern '^sdl_rumble = true$' -Quiet)) { throw 'SDL rumble not saved' }
    cap 'feedback'; key 0x27       # Restore opt-in feedback off before quitting
    key 0x22 5; cap 'system'       # Wheel, Wheel map, Keyboard, Game, System
    key 0x1B                      # Esc: close
    Start-Sleep -Milliseconds 500; cap "closed"
} finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
    $p.WaitForExit(10000) | Out-Null
    try { put_back_saves } finally { Remove-Item $busy -ErrorAction SilentlyContinue }
    Remove-Item Env:GT6_SETTINGS, Env:GT6_SETTINGS_UI, Env:GT6_SETTINGS_UI_LEGACY, Env:FS_HIDE -ErrorAction SilentlyContinue
}
