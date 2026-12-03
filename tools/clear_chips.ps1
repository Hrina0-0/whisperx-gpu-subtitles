<#
    clear_chips.ps1 - remove every attachment chip from the Gemini composer.

    Why this needs to be so careful
    -------------------------------
    * Gemini draws a chip's remove button ("x") only while the mouse hovers
      that chip, and only in the chip's TOP-RIGHT corner.  Clicking the chip
      itself opens the full screen preview instead of removing it.
    * A broken attachment renders red and keeps the send button grey, so it
      has to be gone before anything can be sent.
    * Gemini restores the composer draft across reloads, so leftovers have to
      be deleted by hand.

    The loop therefore is: screenshot -> locate chips -> hover the chip ->
    screenshot again -> template-match the "x" glyph -> click it -> repeat.

    IMPORTANT: this file must stay pure ASCII (Windows PowerShell 5.1 reads
    .ps1 as ANSI).  The window title is passed in on the command line.

    Usage:
        powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass `
            -File clear_chips.ps1 -Title "<gemini window title>"
#>

param(
    [Parameter(Mandatory = $true)][string]$Title,
    [string]$WorkDir = '',
    [string]$Rect = '-8,-8,1928,1040',
    [int]$MaxSteps = 40
)

$ErrorActionPreference = 'Stop'; $here = $PSScriptRoot; if (-not $WorkDir) { $WorkDir = Join-Path (Split-Path -Parent $here) 'work_v4' }

$ui = Join-Path $here 'ui.ps1'
$py = Join-Path (Split-Path -Parent $here) 'asr\.venv\Scripts\python.exe'
$cs = Join-Path $here 'chip_state.py'
$shot = Join-Path $WorkDir 'clear_shot.png'

function Invoke-Ui {
    param(
        [string]$Action,
        [string]$WinTitle,
        [string]$Out = '',
        [int]$X = 0,
        [int]$Y = 0
    )
    $a = @('-NoProfile', '-STA', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass',
        '-File', $ui, '-Action', $Action, '-Title', $WinTitle)
    if ($Out) { $a += @('-Out', $Out) }
    if ($X -ne 0 -or $Y -ne 0) { $a += @('-X', "$X", '-Y', "$Y") }
    & powershell.exe @a
}

function Get-State {
    Invoke-Ui -Action focus -WinTitle $Title | Out-Null
    Invoke-Ui -Action shotw -WinTitle $Title -Out $shot | Out-Null
    $raw = & $py $cs $shot "--rect=$Rect" | Out-String
    if (-not $raw.Trim()) {
        return [pscustomobject]@{ count = 0; chips = @(); red_px = 0 }
    }
    return ($raw.Trim() | ConvertFrom-Json)
}

Invoke-Ui -Action focus -WinTitle $Title | Out-Null

$removed = 0
$noX = 0
for ($step = 1; $step -le $MaxSteps; $step++) {
    $st = Get-State
    if ($st.count -eq 0 -or -not $st.chips -or $st.chips.Count -eq 0) {
        Write-Output "CLEARED after $removed removals"
        exit 0
    }

    # Work on the left-most chip: the right-most one may be clipped by the
    # composer's edge, and a clipped chip has no visible "x" at all.
    $target = $st.chips[0]
    Invoke-Ui -Action move -WinTitle $Title -X $target.center[0] -Y $target.center[1] | Out-Null
    Start-Sleep -Milliseconds 600

    $st2 = Get-State
    $hit = $null
    if ($st2.chips) {
        foreach ($c in $st2.chips) {
            if ($c.x_found -eq $true) { $hit = $c; break }
        }
    }
    if (-not $hit) {
        $noX++
        Write-Output ("NO-X at step {0}: chips={1} red={2}" -f $step, $st2.count, $st2.red_px)
        # Real chips always expose their "x" once hovered (verified score 1.0),
        # so a chip without one is chat content bleeding into the scan band, not
        # a removable attachment.  Bail out after two tries instead of burning
        # 80 seconds on it.
        if ($noX -ge 2) {
            Write-Output ("GIVING UP: {0} chip(s) left without a visible remove button" -f $st2.count)
            exit 2
        }
        continue
    }
    $noX = 0

    Invoke-Ui -Action click -WinTitle $Title -X $hit.x_btn[0] -Y $hit.x_btn[1] | Out-Null
    Start-Sleep -Milliseconds 800
    $removed++
    Write-Output ("STEP {0}: removed chip x0={1} (score {2}), now {3} chips" -f `
        $step, $hit.x0, $hit.x_score, ($st2.count - 1))
}

$st = Get-State
Write-Output ("DONE: {0} chips left, red={1}" -f $st.count, $st.red_px)
exit 0
