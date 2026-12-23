# Build the game on this PC from the player's own disc files.
#   scripts\player\build_game.ps1 [-CheckOnly] [-PrivateTools]
# Uses Visual Studio 2022, LLVM and Python when this PC has them all. If not,
# or with -PrivateTools, offers to download just the needed files into
# build-tools\ (nothing is installed), then runs build_game.py.
# Setup's "Build the game" shortcut and the launcher's Build button start this.
param([switch]$CheckOnly, [switch]$PrivateTools)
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

function Test-InstalledTools {
    $vs = Find-VisualStudio
    return [bool]($vs -and (Test-Clang) -and (Find-Python) -and (Test-BuildTool "cmake" $vs) -and (Test-BuildTool "ninja" $vs))
}

$tools = Join-Path $root "build-tools"
$python = Join-Path $tools "python\python.exe"

function Test-PrivatePython($pin) {
    $digest = Join-Path $tools "python\digest.txt"
    return (Test-Path $python) -and (Test-Path $digest) -and ((Get-Content $digest -Raw).Trim() -eq $pin.sha512)
}

function Test-PrivateTools($pin) {
    if (-not (Test-PrivatePython $pin)) { return $false }
    & $python "scripts\player\get_build_tools.py" --check | Out-Null
    return $LASTEXITCODE -eq 0
}

function Get-PrivatePython($pin) {
    # The rest is fetched by get_build_tools.py, which needs this Python.
    Write-Host "Python from $(([uri]$pin.url).Host)"
    New-Item -ItemType Directory -Force "$tools\downloads" | Out-Null
    $zip = "$tools\downloads\python.zip"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    (New-Object Net.WebClient).DownloadFile($pin.url, $zip)
    if ((Get-FileHash $zip -Algorithm SHA512).Hash -ne $pin.sha512) {
        Remove-Item $zip
        throw "The Python download is not the expected file, so it was not used. Try again."
    }
    foreach ($d in "$tools\python.new", "$tools\python") { if (Test-Path $d) { Remove-Item $d -Recurse -Force } }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = [IO.Compression.ZipFile]::OpenRead($zip)
    try {
        foreach ($e in $z.Entries) {       # pip is not used, and its paths are too long for some folders
            if ($e.FullName -notlike "tools/*" -or $e.FullName -match "\.\.|/$|^tools/Lib/(site-packages|ensurepip)/") { continue }
            $out = Join-Path "$tools\python.new" $e.FullName
            New-Item -ItemType Directory -Force (Split-Path $out) | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $out)
        }
    } finally { $z.Dispose() }
    Move-Item "$tools\python.new\tools" "$tools\python"
    Set-Content "$tools\python\digest.txt" $pin.sha512 -Encoding ascii
    Remove-Item "$tools\python.new" -Recurse -Force
    Remove-Item $zip
}

$code = 1
try {
    Update-ToolPath
    $list = Get-Content "config\build_tools.json" -Raw | ConvertFrom-Json
    $pin = $list | Where-Object { $_.id -eq "python" }
    $private = $PrivateTools -or (Test-PrivateTools $pin) -or -not (Test-InstalledTools)
    if ($CheckOnly) {
        "Visual Studio: $(Find-VisualStudio)"; "Python: $(Find-Python)"; "Clang: $(Test-Clang)"
        "Uses: $(if ($private) { 'build-tools' } else { 'installed tools' })"
        $ready = -not $private -or (Test-PrivateTools $pin)
        "Ready: $ready"
        exit [int](-not $ready)
    }
    Write-Host "This turns your own disc's program into a Windows game. It happens on this PC;"
    Write-Host "nothing from your disc is sent anywhere. Keep this window open.`n"
    if (-not (Test-Path "input\EMAIN.ELF")) {
        throw "Your game is not set up yet. Open the Project Slipstream launcher and do First-time setup, then build."
    }
    $fetch = $private -and -not (Test-PrivateTools $pin)
    $need = if ($fetch) { 8 } else { 6 }
    $free = (Get-Item $root).PSDrive.Free / 1GB
    if ($free -lt $need) { throw ("Drive {0} has {1:N1} GB free; the build needs about {2} GB." -f (Get-Item $root).PSDrive.Name, $free, $need) }
    if ($fetch) {
        $mb = ($list | Measure-Object -Property size -Sum).Sum / 1e6
        Write-Host ("The build needs free tools, a download of about {0:N0} MB. They go into the folder" -f $mb)
        Write-Host "  $tools"
        Write-Host "and nothing is installed in Windows. You can delete that folder after the build."
        Write-Host "Each file comes from its own publisher, under that publisher's terms:`n"
        $list | Group-Object license | ForEach-Object {
            Write-Host "  $($_.Group[0].publisher): $(($_.Group | ForEach-Object { $_.id }) -join ', ')"
            Write-Host "    $($_.Name)"
        }
        Write-Host "`nMicrosoft's build tools need a Visual Studio licence; the Community one is free for"
        Write-Host "personal use. Please read the terms above before you agree."
        if ((Read-Host "`nDo you accept these terms and want to download the tools now? [y/N]") -notmatch "^[Yy]") {
            throw "Nothing was downloaded."
        }
        if (-not (Test-PrivatePython $pin)) { Get-PrivatePython $pin }
        & $python "scripts\player\get_build_tools.py"
        if ($LASTEXITCODE) { throw "The tools are not complete. Start the build again to go on from here." }
    }
    if ($private) { $env:SLIPSTREAM_BUILD_TOOLS = $tools; $py = $python }
    else { Remove-Item Env:SLIPSTREAM_BUILD_TOOLS -ErrorAction SilentlyContinue; $py = Find-Python }
    & $py "scripts\player\build_game.py"
    $code = $LASTEXITCODE
    if ($code -eq 0) { Write-Host "`nThe game is built. Open the Project Slipstream launcher and choose Play." -ForegroundColor Green }
} catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Yellow
}
if (-not $CheckOnly) { Read-Host "`nPress Enter to close" | Out-Null }
exit $code
