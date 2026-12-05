<#
.SYNOPSIS
    处理视频，产出 SRT 字幕，并自动自检。

.DESCRIPTION
    用法：

        powershell -ExecutionPolicy Bypass -File scripts\run.ps1 "<视频路径>"
        powershell -ExecutionPolicy Bypass -File scripts\run.ps1 "<视频1>" "<视频2>"

    它做四件事，全都不用助手操心：

      1. 缺识别模型就补下；识别出语种后只补那一份对齐模型。
      2. 处理视频：默认两趟（先识别再对齐），8 GB 显卡上不会被显存换页卡死。
      3. 跑自检：两条硬红线（字幕整条落在语音区间外的条数、重新起句滞后超过 1 秒的处数）
         和字数差；不通过就以非零退出码结束。
      4. 打印 [report] 段：字幕路径、语种、条数、耗时、显存峰值、自检结论、抽查 3 条。
         助手把这一段原样转述给用户即可。

    退出码：0 = 全部通过；1 = 有红线或失败；2 = 环境/参数问题（脚本自己会说明）。

    Linux / macOS 直接用：python3 scripts/run.py "<视频路径>"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0, ValueFromRemainingArguments = $true)]
    [string[]]$Media,
    [string]$Out = ''
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runner = Join-Path $root 'scripts\run.py'

if (-not $Media -or $Media.Count -eq 0) {
    Write-Host "[stop] 没给视频路径。"
    Write-Host "用法：powershell -ExecutionPolicy Bypass -File scripts\run.ps1 `"<视频路径>`""
    exit 2
}

# run.py 只依赖标准库，用哪个 Python 都行；优先用仓库里的虚拟环境。
$py = Join-Path $root 'asr\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $py)) {
    $py = $null
    foreach ($cand in @('py', 'python3', 'python')) {
        $cmd = Get-Command $cand -ErrorAction SilentlyContinue
        if ($null -eq $cmd) { continue }
        $ver = (& $cand -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null | Select-Object -First 1)
        if (-not $ver) { continue }
        $major = "$ver".Trim().Split('.')[0]
        if ([int]$major -ge 3) { $py = $cand; break }
    }
    if (-not $py) {
        Write-Host "[stop] 找不到能用的 Python 3。先装 Python 3.13，再跑 scripts\setup_env.ps1。"
        exit 2
    }
    Write-Host "[note] 没找到 asr\.venv，用系统 Python（$py）跑编排脚本。"
}

$argsList = @($runner) + $Media
if ($Out) { $argsList += @('--out', $Out) }

& $py @argsList
$rc = $LASTEXITCODE

if ($rc -eq 0) {
    Write-Host "[ok] 处理完成，上面的 [report] 段请原样转述给用户。"
} elseif ($rc -eq 1) {
    Write-Host "[error] 有红线未通过或处理失败：请把上面的原始报错一起给用户，不要说完成。"
} else {
    Write-Host "[error] 脚本没能跑完（退出码 $rc）：请把上面的原始报错给用户。"
}
exit $rc
