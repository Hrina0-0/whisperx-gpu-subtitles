<#
    gemini_runall.ps1 - the whole hard-subtitle pipeline in one command.

        detect -> send to Gemini -> parse -> build SRT -> validate

    The translation happens in the user's own Chrome (Gemini), no API and no
    prompt: the screenshots are pasted into the composer as image attachments
    and the replies are copied back out.

    IMPORTANT: this file must stay pure ASCII. Windows PowerShell 5.1 reads
    .ps1 files as ANSI unless they carry a UTF-8 BOM, and any non-ASCII byte
    inside a string literal makes the parser bail out with "The string is
    missing the terminator". Non-ASCII values (paths, window titles) are
    passed in from the command line.

    Usage:
        powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File gemini_runall.ps1 `
            -Video "D:\video.mp4" -Band "486,541" -Prefix w3 -OutSrt "D:\video_zh.srt"

    Steps can be skipped with -SkipDetect / -SkipGemini / -SkipBuild so a
    half-finished run can be resumed.
#>

param(
    [Parameter(Mandatory = $true)][string]$Video,
    [string]$Band = '',
    [string]$Prefix = 'sub',
    [string]$OutSrt = '',
    [string]$WorkDir = '',
    [string]$Title = 'Chrome',
    [int]$MaxImages = 10,
    [int]$Fps = 10,
    [string]$Title2 = '',
    [string]$Detector = 'sub',
    [string]$Exclude = '',
    [switch]$LabelCrop,
    [switch]$SkipDetect,
    [switch]$SkipGemini,
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $scriptDir
$python = Join-Path $root 'asr\.venv\Scripts\python.exe'
$detect = Join-Path $scriptDir 'detect_subtitle.py'
if ($Detector -eq 'overlay') {
    $detect = Join-Path $scriptDir 'detect_overlay.py'
}
$parse = Join-Path $scriptDir 'parse_gemini.py'
$build = Join-Path $scriptDir 'build_srt.py'
$validate = Join-Path $scriptDir 'validate_srt.py'
$batch = Join-Path $scriptDir 'gemini_batch.ps1'

if (-not (Test-Path -LiteralPath $python)) { throw "python not found: $python" }
if (-not (Test-Path -LiteralPath $Video)) { throw "video not found: $Video" }

if (-not $WorkDir) {
    $WorkDir = Join-Path $root ("work_" + $Prefix)
}
if (-not (Test-Path -LiteralPath $WorkDir)) {
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
}
if (-not $OutSrt) {
    $base = [System.IO.Path]::GetFileNameWithoutExtension($Video)
    $OutSrt = Join-Path ([System.IO.Path]::GetDirectoryName($Video)) ($base + '_huanying.srt')
}

$segmentsJson = Join-Path $WorkDir 'segments.json'
$rawTxt = Join-Path $WorkDir 'gemini_raw.txt'
$translationsJson = Join-Path $WorkDir 'translations.json'
$cropsDir = Join-Path $WorkDir 'crops'

function Write-Step {
    param([string]$Message)
    Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $Message)
}

# ---------------------------------------------------------------- 1. detect
if (-not $SkipDetect) {
    Write-Step "detect: locating the burned-in subtitles"
    $dargs = @($detect, '--video', $Video, '--out', $WorkDir, '--prefix', $Prefix, '--fps', $Fps)
    if ($Band) { $dargs += @('--band', $Band) }
    if ($Exclude) { $dargs += @('--exclude', $Exclude) }
    if ($LabelCrop) { $dargs += @('--label-crop') }
    & $python @dargs | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "detect failed: $detect" }
    Write-Step ("detect: {0}" -f $segmentsJson)
} else {
    Write-Step "skip detect"
}

# ---------------------------------------------------------------- 2. gemini
if (-not $SkipGemini) {
    Write-Step "gemini: sending the crops in batches of $MaxImages"
    $gargs = @('-NoProfile', '-STA', '-ExecutionPolicy', 'Bypass', '-File', $batch,
               '-InDir', $cropsDir, '-Prefix', $Prefix, '-Out', $rawTxt,
               '-Title', $Title, '-MaxImages', $MaxImages, '-WorkDir', (Join-Path $WorkDir '_geminibatch'))
    & powershell.exe @gargs
    if (-not (Test-Path -LiteralPath $rawTxt)) { throw "gemini_batch.ps1 produced no reply" }
    Write-Step ("gemini: replies in {0}" -f $rawTxt)
} else {
    Write-Step "skip gemini"
}

# ---------------------------------------------------------------- 3. parse
Write-Step "parse: reading the replies"
& $python $parse $rawTxt -o $translationsJson
if ($LASTEXITCODE -ne 0) { throw "parse_gemini.py failed" }

# ---------------------------------------------------------------- 4. build
if (-not $SkipBuild) {
    Write-Step "build: assembling the SRT"
    & $python $build --segments $segmentsJson --translations $translationsJson -o $OutSrt
    if ($LASTEXITCODE -ne 0) { throw "build_srt.py failed" }
    Write-Step ("build: {0}" -f $OutSrt)

    Write-Step "validate: checking the result"
    & $python $validate $OutSrt
    $rc = $LASTEXITCODE
    if ($rc -ne 0) { Write-Warning "validate_srt.py reported problems (exit $rc)" }
} else {
    Write-Step "skip build"
}

Write-Step "done"
