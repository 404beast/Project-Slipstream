# Build the game on this PC from the player's own disc files.
#   scripts\player\build_game.ps1 [-CheckOnly]
# Finds the free tools the build needs, offers to install missing ones with
# winget (which shows each licence itself), then runs build_game.py.
# Setup's "Build the game" shortcut and the launcher's Build button start this.
param([switch]$CheckOnly)
$ErrorActionPreference = "Stop"
$root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Set-Location $root
$Host.UI.RawUI.WindowTitle = "Project Slipstream: building the game"

function Update-ToolPath {
    $env:PATH = (@([Environment]::GetEnvironmentVariable("PATH", "Machine"),
                   [Environment]::GetEnvironmentVariable("PATH", "User"), $env:PATH) -ne $null) -join ";"
}

function Find-VisualStudio {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) { return $null }
    & $vswhere -products * -latest -version "[17.0,18.0)" -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}

function Test-Clang {
    $exe = "C:\Program Files\LLVM\bin\clang-cl.exe"
    if (-not (Test-Path $exe)) { return $false }
    $v = (& $exe --version | Select-Object -First 1)
    return ($v -match "version (\d+)" -and [int]$Matches[1] -ge 18)
}

function Find-Python {
    # Candidates are run: the Microsoft Store placeholder is a python.exe that is not Python.
    $tries = @(@("py", "-3"), @("python"))
    foreach ($d in Get-ChildItem "$env:LOCALAPPDATA\Programs\Python", $env:ProgramFiles -Filter "Python3*" -Directory -ErrorAction SilentlyContinue) {
        $tries += , @("$($d.FullName)\python.exe")
    }
    foreach ($t in $tries) {
        if (-not (Get-Command $t[0] -ErrorAction SilentlyContinue)) { continue }
        $rest = @($t | Select-Object -Skip 1)
        try { $out = & $t[0] @rest -c "import sys; print(sys.executable if sys.version_info >= (3, 10) and sys.maxsize > 2**32 else '')" 2>$null } catch { $out = $null }
        if ($LASTEXITCODE -eq 0 -and $out) { return "$out".Trim() }
    }
    return $null
}

function Test-BuildTool([string]$name, [string]$vs) {
    if (Get-Command $name -ErrorAction SilentlyContinue) { return $true }
    # vcvars64.bat puts these on PATH when the Visual Studio component is there.
    return [bool]($vs -and (Get-ChildItem "$vs\Common7\IDE\CommonExtensions\Microsoft\CMake" -Recurse -Filter "$name.exe" -ErrorAction SilentlyContinue))
}

function Get-MissingTools {
    $vs = Find-VisualStudio
    $missing = @()
    if (-not $vs) {
        $missing += @{ Name = "Visual Studio 2022 Build Tools, C++ (Microsoft, about 7 GB)"; Id = "Microsoft.VisualStudio.2022.BuildTools"
            More = @("--override", "--passive --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended") }
    }
    if (-not (Test-Clang)) { $missing += @{ Name = "LLVM / Clang (LLVM project, about 3 GB)"; Id = "LLVM.LLVM"; More = @() } }
    if (-not (Find-Python)) { $missing += @{ Name = "Python 3.13 (Python Software Foundation)"; Id = "Python.Python.3.13"; More = @() } }
    if ($vs) {       # the Build Tools above bring both
        if (-not (Test-BuildTool "cmake" $vs)) { $missing += @{ Name = "CMake (Kitware)"; Id = "Kitware.CMake"; More = @() } }
        if (-not (Test-BuildTool "ninja" $vs)) { $missing += @{ Name = "Ninja"; Id = "Ninja-build.Ninja"; More = @() } }
    }
    return , $missing
}

$code = 1
try {
    Update-ToolPath
    $missing = Get-MissingTools
    if ($CheckOnly) {
        "Visual Studio: $(Find-VisualStudio)"; "Python: $(Find-Python)"; "Clang: $(Test-Clang)"
        "Missing: $($missing.Count)"; $missing | ForEach-Object { "  " + $_.Name }
        exit $missing.Count
    }
    Write-Host "This turns your own disc's program into a Windows game. It happens on this PC;"
    Write-Host "nothing from your disc is sent anywhere. Keep this window open.`n"
    if (-not (Test-Path "input\EMAIN.ELF")) {
        throw "Your game is not set up yet. Open the Project Slipstream launcher and do First-time setup, then build."
    }
    $free = (Get-Item $root).PSDrive.Free / 1GB
    if ($free -lt 6) { throw ("Drive {0} has {1:N1} GB free; the build needs about 6 GB." -f (Get-Item $root).PSDrive.Name, $free) }
    if ($missing.Count) {
        Write-Host "These free tools are needed first:"
        $missing | ForEach-Object { Write-Host "  - $($_.Name)" }
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            throw "winget is missing. Install 'App Installer' from the Microsoft Store, or the tools above by hand, then try again."
        }
        if ((Read-Host "`nInstall them now with winget? Windows will ask for permission. [y/N]") -notmatch "^[Yy]") {
            throw "Nothing was installed."
        }
        foreach ($m in $missing) {
            Write-Host "`nInstalling $($m.Name)..."
            $more = $m.More
            & winget install --exact --id $m.Id --source winget @more
        }
        Update-ToolPath
        $still = Get-MissingTools
        if ($still.Count) { throw "Still missing: $(($still | ForEach-Object { $_.Name }) -join ', '). Restart the PC and try again." }
    }
    & (Find-Python) "scripts\player\build_game.py"
    $code = $LASTEXITCODE
    if ($code -eq 0) { Write-Host "`nThe game is built. Open the Project Slipstream launcher and choose Play." -ForegroundColor Green }
} catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Yellow
}
if (-not $CheckOnly) { Read-Host "`nPress Enter to close" | Out-Null }
exit $code
