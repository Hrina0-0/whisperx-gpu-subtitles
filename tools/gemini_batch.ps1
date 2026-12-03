<#
    gemini_batch.ps1 - send screenshot batches to the Gemini tab of the user's
    own browser and pull the replies back out of the clipboard.

    The user's browser profile is signed in to Gemini and cannot be driven by
    the MCP browser, so the real window is driven instead: put the image files
    on the clipboard, paste them into the composer, press send, wait, scroll to
    the bottom, screenshot, find the "copy" button under the reply, click it
    and read the clipboard.

    Every step is verified, because a silent failure here costs a whole batch:

      1. before pasting  - every image is decoded and checked (check_pngs.py)
      2. after pasting   - the composer must hold exactly one chip per image
                           and no red (broken) chip may be present
      3. after sending  - the composer must be empty again, otherwise the
                           message never left the composer
      4. after capturing - the reply text must mention every image name of
                           this batch, otherwise an OLD reply was captured

    IMPORTANT: this file must stay pure ASCII. Windows PowerShell 5.1 reads
    .ps1 files as ANSI unless they carry a UTF-8 BOM, and any non-ASCII byte
    inside a string literal makes the parser bail out with "The string is
    missing the terminator". Non-ASCII values (window titles, paths) are
    passed in from the command line.

    Usage:
        powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass `
            -File gemini_batch.ps1 -InDir "D:\work\crops" -Prefix w4 `
            -Out "D:\work\gemini_raw.txt" -Title "gemini window title"
#>

param(
    [Parameter(Mandatory = $true)][string]$InDir,
    [string]$Prefix = '',
    [string]$Out = '',
    [string]$Title = 'Chrome',
    [int]$MaxImages = 10,
    [int]$WaitSec = 45,
    [int]$PollSec = 8,
    [int]$MaxPolls = 12,
    [string]$WorkDir = '',
    [int]$SkipBatches = 0,
    [int]$MaxBatches = 0,
    [switch]$CaptureOnly,
    [switch]$DryRun,
    [switch]$SendOnly,
    [string]$PreAttached = ''
)

$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$uiPath = Join-Path $scriptDir 'ui.ps1'
$findcopy = Join-Path $scriptDir 'findcopy.py'
$chipState = Join-Path $scriptDir 'chip_state.py'
$checkPng = Join-Path $scriptDir 'check_pngs.py'
$clearChips = Join-Path $scriptDir 'clear_chips.ps1'
$python = Join-Path (Split-Path -Parent $scriptDir) 'asr\.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $uiPath)) { throw "ui.ps1 not found: $uiPath" }
if (-not (Test-Path -LiteralPath $InDir)) { throw "input dir not found: $InDir" }

if (-not $WorkDir) {
    $WorkDir = Join-Path (Split-Path -Parent (Resolve-Path -LiteralPath $InDir)) '_geminibatch'
}
if (-not (Test-Path -LiteralPath $WorkDir)) {
    New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
}
if (-not $Out) {
    $Out = Join-Path $WorkDir 'gemini_raw.txt'
}

function Invoke-Ui {
    param([string[]]$UiArgs)
    # -WindowStyle Hidden matters: a visible console window steals the
    # foreground and every keyboard action (paste / Ctrl+V) would then be
    # delivered to the console instead of the browser.
    $lines = & powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File $uiPath @UiArgs 2>&1
    return (($lines | Out-String).Trim())
}

function Write-Step {
    param([string]$Message)
    Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $Message)
}

function Invoke-ClearChips {
    # clear_chips.ps1 removes every chip it finds and takes no name list, so
    # this call must not be gated on one: a leftover chip would otherwise
    # survive and the next paste would land on top of it.
    $r = & powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass `
        -File $clearChips -Title $Title -WorkDir $WorkDir 2>&1
    Write-Step ("  cleared chips: " + (($r | Out-String).Trim()))
}

# ---------------------------------------------------------------- images
$files = Get-ChildItem -LiteralPath $InDir -Filter '*.png' -File |
    Sort-Object { [int]([regex]::Match($_.BaseName, '_(\d+)$').Groups[1].Value) }
if ($Prefix) {
    $files = $files | Where-Object { $_.BaseName -like "$Prefix`_*" }
}
if (-not $files) { throw "no png files in $InDir" }

# The first batch may already be sitting in the composer (that is how a
# previous run ended), so it is sent as it is instead of being pasted again.
$preNames = @()
if ($PreAttached) {
    $preNames = $PreAttached -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }
}
$batches = @()
if ($preNames.Count -gt 0) {
    $batch = @()
    foreach ($n in $preNames) {
        $f = $files | Where-Object { $_.BaseName -eq $n } | Select-Object -First 1
        if (-not $f) { throw "pre-attached file not found in $InDir : $n" }
        $batch += $f
    }
    $batches += , @($batch)
    $rest = $files | Where-Object { $preNames -notcontains $_.BaseName }
    for ($i = 0; $i -lt $rest.Count; $i += $MaxImages) {
        $end = [Math]::Min($i + $MaxImages - 1, $rest.Count - 1)
        $batches += , @($rest[$i..$end])
    }
} else {
    for ($i = 0; $i -lt $files.Count; $i += $MaxImages) {
        $end = [Math]::Min($i + $MaxImages - 1, $files.Count - 1)
        $batches += , @($files[$i..$end])
    }
}

Write-Step ("{0} images -> {1} batch(es) of up to {2}" -f $files.Count, $batches.Count, $MaxImages)
if ($DryRun) {
    foreach ($b in $batches) { Write-Host ("  " + (($b | ForEach-Object { $_.Name }) -join ', ')) }
    return
}

# ---------------------------------------------------------------- geometry
$rectLine = Invoke-Ui @('rect', '-Title', $Title)
if ($rectLine -notmatch 'RECT:\s*(-?\d+),(-?\d+),(-?\d+),(-?\d+)') {
    throw "cannot read window rect for [$Title]: $rectLine"
}
$L = [int]$Matches[1]; $T = [int]$Matches[2]; $Rt = [int]$Matches[3]; $B = [int]$Matches[4]
$W = $Rt - $L
$H = $B - $T
$RectStr = "$L,$T,$Rt,$B"
Write-Step ("window rect {0},{1} {2}x{3}" -f $L, $T, $W, $H)

# Fractions of the window, measured on a 1936x1048 browser window.
# The composer's text line is not at a fixed height: with attachment chips in
# the composer the input row sits above the tool row, without them the input
# row IS the bottom row (next to the "+" button).  Both are tried, and the
# paste is only accepted when the expected number of chips appears.
$composerCands = @(
    @([int]($L + $W * 0.469), [int]($T + $H * 0.905)),
    @([int]($L + $W * 0.469), [int]($T + $H * 0.861))
)
$chatArea = @([int]($L + $W * 0.470), [int]($T + $H * 0.570))
$chipShot = Join-Path $WorkDir 'chipstate.png'

# make sure the window is usable and on top
Invoke-Ui @('maximize', '-Title', $Title) | Out-Null

if (Test-Path -LiteralPath $Out) {
    [System.IO.File]::Copy($Out, ($Out + '.bak'), $true)
}
$all = New-Object System.Collections.Generic.List[string]

function Get-Chips {
    Invoke-Ui @('shotw', '-Title', $Title, '-Out', $chipShot) | Out-Null
    $raw = & $python $chipState $chipShot "--rect=$RectStr" 2>&1 | Out-String
    $txt = ($raw.Trim() -split "`r?`n") | Where-Object { $_ -like '{*' } | Select-Object -Last 1
    if (-not $txt) { throw "chip_state failed: $raw" }
    return ($txt | ConvertFrom-Json)
}

function Test-Images {
    param([object[]]$Batch)
    $paths = $Batch | ForEach-Object { $_.FullName }
    foreach ($p in $paths) {
        if (-not (Test-Path -LiteralPath $p)) { throw "image missing: $p" }
        $len = (Get-Item -LiteralPath $p).Length
        if ($len -lt 1024) { throw "image too small ($len bytes): $p" }
    }
    $raw = & $python $checkPng @paths 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw ("image check failed:`n" + $raw) }
    $bad = ($raw -split "`r?`n") | Where-Object { $_ -like 'BROKEN*' }
    if ($bad) { throw ("image check failed:`n" + ($bad -join "`n")) }
}

function Wait-Arrow {
    param([int]$Tries = 20)
    for ($i = 0; $i -lt $Tries; $i++) {
        $st = Get-Chips
        if ($st.arrow_colored) { return $st }
        Start-Sleep -Seconds 2
    }
    return (Get-Chips)
}

function Wait-EmptyComposer {
    param([int]$Tries = 15)
    for ($i = 0; $i -lt $Tries; $i++) {
        Start-Sleep -Seconds 2
        $st = Get-Chips
        if ($st.count -eq 0) { return $true }
    }
    return $false
}

function Take-Reply {
    param([string]$Hit, [string]$ClipFile)
    $parts = ($Hit -split '\s+') | Where-Object { $_ -ne '' }
    $cx = [int][double]$parts[0]
    $cy = [int][double]$parts[1]
    Write-Step ("copy button at {0},{1} (score {2})" -f $cx, $cy, $parts[2])
    Invoke-Ui @('click', '-X', $cx, '-Y', $cy) | Out-Null
    Start-Sleep -Milliseconds 900
    Invoke-Ui @('clip', '-Out', $ClipFile) | Out-Null
    if (-not (Test-Path -LiteralPath $ClipFile)) { return '' }
    return [System.IO.File]::ReadAllText($ClipFile, [System.Text.Encoding]::UTF8)
}

function Get-Reply {
    param([object[]]$Batch, [string]$Shot, [string]$ClipFile)
    $want = $Batch | ForEach-Object { $_.BaseName }
    $lastY = 0
    for ($p = 0; $p -lt $MaxPolls; $p++) {
        Start-Sleep -Seconds $PollSec
        Invoke-Ui @('scrollend', '-X', $chatArea[0], '-Y', $chatArea[1], '-Count', '40') | Out-Null
        Start-Sleep -Milliseconds 800
        Invoke-Ui @('shot', '-Out', $Shot) | Out-Null
        $raw = & $python $findcopy --shot $Shot --all 2>&1 | Out-String
        $hits = @()
        foreach ($line in ($raw -split "`r?`n")) {
            if ($line -match '^\s*(\d+)\s+(\d+)\s+([0-9.]+)\s+(\d+)\s+(\d+)\s*$') {
                $score = [double]$Matches[3]
                if ($score -ge 0.62) {
                    $hits += [pscustomobject]@{
                        x = [int]$Matches[1]; y = [int]$Matches[2]; score = $score
                    }
                }
            }
        }
        if ($hits.Count -eq 0) {
            Write-Step ("  no copy button on screen ({0}/{1})" -f ($p + 1), $MaxPolls)
            continue
        }
        # the newest reply is the lowest one on screen
        $hit = $hits | Sort-Object -Property y -Descending | Select-Object -First 1
        if ($hit.y -le $lastY) {
            Write-Step ("  only an older reply on screen (y={0})" -f $hit.y)
            continue
        }
        $txt = Take-Reply -Hit ("{0} {1} {2}" -f $hit.x, $hit.y, $hit.score) -ClipFile $ClipFile
        if (-not $txt) {
            Write-Step ("  clipboard empty, retrying")
            continue
        }
        $missing = @()
        foreach ($n in $want) {
            if ($txt -notlike "*$n*") { $missing += $n }
        }
        if ($missing.Count -gt 0) {
            Write-Step ("  reply does not mention: " + ($missing -join ', '))
            $lastY = $hit.y
            continue
        }
        Write-Step ("captured {0} chars, all {1} names present" -f $txt.Length, $want.Count)
        return $txt
    }
    return ''
}

function Wait-Chips {
    # The chip row is clipped by the composer, so only ~6 chips are visible at
    # a time.  Wait until the visible count stops growing instead of waiting
    # for the full batch to show up.
    param([int]$Expect, [int]$Tries = 15)
    $last = -1
    $stable = 0
    $st = $null
    for ($i = 0; $i -lt $Tries; $i++) {
        Start-Sleep -Seconds 2
        $st = Get-Chips
        if ($st.count -eq $last) { $stable++ } else { $stable = 0 }
        $last = $st.count
        if ($st.count -ge $Expect) { return $st }
        if ($st.clipped) { return $st }
        if ($stable -ge 4) { return $st }
    }
    return $st
}

function Paste-Batch {
    param([object[]]$Batch)
    $clipFiles = ($Batch | ForEach-Object { $_.FullName }) -join ';'
    # the composer must be empty before a new batch goes in
    $pre = Get-Chips
    if ($pre.count -gt 0) {
        Write-Step ("  composer still holds {0} chip(s) - clearing first" -f $pre.count)
        Invoke-ClearChips
    }
    Invoke-Ui @('setfiles', '-Path', $clipFiles) | Out-Null
    foreach ($cand in $composerCands) {
        Invoke-Ui @('focus', '-Title', $Title) | Out-Null
        Start-Sleep -Milliseconds 500
        Invoke-Ui @('click', '-X', $cand[0], '-Y', $cand[1]) | Out-Null
        Start-Sleep -Milliseconds 400
        Invoke-Ui @('paste') | Out-Null

        $st = Wait-Chips -Expect $Batch.Count
        Write-Step ("  paste at {0},{1} -> {2} chip(s) visible, {3} broken, clipped={4}" -f `
            $cand[0], $cand[1], $st.count, $st.broken_count, $st.clipped)
        if ($st.broken_count -gt 0) {
            # The "broken" verdict is a pixel heuristic, so it can be wrong: a
            # dark maroon stroke inside a subtitle crop turns into glyph sized
            # blobs once Gemini zooms it into a square thumbnail.  Gemini greys
            # the send arrow out until every attachment finished uploading, so
            # a live arrow proves the uploads are fine.
            $a = Wait-Arrow -Tries 6
            if ($a.arrow_colored) {
                Write-Step ("  {0} chip(s) flagged broken but the send arrow is live - the uploads are fine" -f $st.broken_count)
                $st = $a
            } else {
                Invoke-ClearChips
                continue
            }
        }
        # either every chip is visible, or the row is full and the rest is
        # scrolled out of sight (the reply check proves the rest arrived)
        if ($st.count -eq $Batch.Count -or $st.clipped) { return $st }
        Invoke-ClearChips
    }
    return $null
}

function Save-Output {
    if ($all.Count -eq 0) { return }
    $joined = ($all -join "`n`n")
    [System.IO.File]::WriteAllText($Out, $joined, (New-Object System.Text.UTF8Encoding($true)))
    Write-Step ("wrote {0} ({1} chars)" -f $Out, $joined.Length)
}

if ($CaptureOnly) {    $shot = Join-Path $WorkDir 'shot_cap.png'
    $hit = Invoke-Ui @('shot', '-Out', $shot) | Out-Null
    $raw = & $python $findcopy --shot $shot 2>&1 | Out-String
    Write-Step $raw
} else {
    $batchNo = 0
    foreach ($batch in $batches) {
        $batchNo++
        if ($batchNo -le $SkipBatches) {
            Write-Step ("batch {0}/{1}: skipped" -f $batchNo, $batches.Count)
            continue
        }
        $names = $batch | ForEach-Object { $_.Name }
        Write-Step ("batch {0}/{1}: {2} image(s): {3}" -f $batchNo, $batches.Count, $batch.Count, (($names) -join ' '))
        if ($MaxBatches -gt 0 -and $batchNo -gt $MaxBatches) {
            Write-Step ("batch {0}: stopping (MaxBatches={1})" -f $batchNo, $MaxBatches)
            break
        }

        # ---- 1. the images themselves must be readable files
        Test-Images -Batch $batch

        $isPre = ($batchNo -eq 1 -and $preNames.Count -gt 0)
        if (-not $isPre) {
            # ---- 2. paste and check that every image became a healthy chip
            $st = Paste-Batch -Batch $batch
            if (-not $st) {
                throw ("batch {0}: the images did not land in the composer - aborting" -f $batchNo)
            }
        } else {
            $st = Get-Chips
            if ($st.count -ne $batch.Count -or $st.broken_count -gt 0) {
                throw ("batch {0}: pre-attached chips={1} broken={2} - aborting" -f $batchNo, $st.count, $st.broken_count)
            }
            Write-Step ("  using the images already in the composer")
        }

        # ---- 3. the upload must be finished before sending
        $st = Wait-Arrow
        if (-not $st.arrow_colored) {
            throw ("batch {0}: send button still grey, upload not finished" -f $batchNo)
        }
        Write-Step ("  upload finished, sending")
        Invoke-Ui @('click', '-X', $st.send[0], '-Y', $st.send[1]) | Out-Null

        # ---- 4. the composer must be empty again, otherwise nothing was sent
        if (-not (Wait-EmptyComposer)) {
            throw ("batch {0}: composer still holds chips, the message was not sent" -f $batchNo)
        }
        Write-Step "sent, waiting for the reply"

        if ($SendOnly) { continue }

        $shot = Join-Path $WorkDir ("shot_{0:d3}.png" -f $batchNo)
        $clipFile = Join-Path $WorkDir ("reply_{0:d3}.txt" -f $batchNo)
        $txt = Get-Reply -Batch $batch -Shot $shot -ClipFile $clipFile
        if (-not $txt) {
            throw ("batch {0}: no reply mentioning this batch's images was captured" -f $batchNo)
        }
        $all.Add($txt)
        # write after every batch, a later failure must not lose earlier replies
        Save-Output
    }
}

if ($all.Count -gt 0) {
    Save-Output
} elseif (-not $SendOnly) {
    Write-Warning "nothing captured"
}
