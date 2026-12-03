<#
    GPU 版 WhisperX 字幕提取 - 一键调用

    用法:
        .\sub.ps1 "D:\视频.mp4"
        .\sub.ps1 "D:\a.mp4" --lang en
        .\sub.ps1 "D:\a.mp4" --out "D:\字幕"
        .\sub.ps1 "D:\a.mp4" --no-align

    其余参数原样透传给 transcribe.py。
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Media,

    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Rest
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$script = Join-Path $PSScriptRoot 'transcribe.py'

if (-not (Test-Path $python)) {
    Write-Error "找不到虚拟环境：$python"
}
if (-not (Test-Path $Media)) {
    Write-Error "找不到文件：$Media"
}

& $python $script $Media @Rest
exit $LASTEXITCODE
