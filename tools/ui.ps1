<#
    ui.ps1 - Win32 UI automation driver for the Gemini subtitle-translation workflow.

    Why a script and not the Computer Use tool: the user's own Chrome profile is
    signed in to Gemini, and that profile cannot be driven by the MCP browser.
    So we drive the real window: focus it, paste a file list into the composer,
    click send, scroll to the bottom, screenshot, and click the "copy" button
    under the reply to pull the text out of the clipboard.

    IMPORTANT: this file must stay pure ASCII. Windows PowerShell 5.1 reads .ps1
    files as ANSI unless they carry a UTF-8 BOM, and any non-ASCII byte in a
    here-string or string literal makes the parser bail out with
    "The string is missing the terminator". Non-ASCII values (window titles,
    paths) are passed in from the command line instead.

    Usage (Windows PowerShell 5.1, -STA required for the clipboard):
        powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File ui.ps1 -Action shot -Out C:\tmp\s.png

    Actions:
        list            list visible top-level windows (title + rect)
        focus           bring the window matching -Title to the foreground
        maximize        maximize the matching window
        restore         un-maximize the matching window (never touches a non-minimized window)
        rect            print the matching window rect
        notop           toggle the matching window always-on-top
        shot            full-screen screenshot -> -Out (png)
        shotw           screenshot of just the matching window -> -Out (png)
        click           left-click at screen (-X,-Y)
        move            move the mouse to screen (-X,-Y) without clicking (hover)
        paste           Ctrl+V into the focused window
        copyall         Ctrl+A then Ctrl+C in the focused window
        keys            send a SendKeys sequence, e.g. "END", "^a", "+{END}"
        scrollend       wheel-scroll down at (-X,-Y), -Count notches
        setfiles        put a CF_HDROP file list (semicolon separated -Path) on the clipboard
        settext         put the contents of a text file (-Path) on the clipboard as text
        clip            write the clipboard text to -Out
        getclipfiles    print the file list currently on the clipboard
#>

param(
    [Parameter(Mandatory = $true)][string]$Action,
    [string]$Title = 'Gemini',
    [string]$Path = '',
    [string]$Out = '',
    [int]$X = 0,
    [int]$Y = 0,
    [int]$Count = 10,
    [string]$Keys = '',
    [int]$WaitMs = 0
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

Add-Type @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public class U32 {
    [DllImport("user32.dll", SetLastError = true)]
    public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr hWnd);
    [DllImport("user32.dll", SetLastError = true)] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT r);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, uint data, IntPtr extra);
    [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, IntPtr extra);
    [DllImport("user32.dll")] public static extern bool GetCursorPos(out POINT p);
    [DllImport("user32.dll")] public static extern bool OpenClipboard(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool CloseClipboard();
    [DllImport("user32.dll")] public static extern bool EmptyClipboard();
    [DllImport("user32.dll")] public static extern IntPtr GetClipboardData(uint fmt);
    [DllImport("user32.dll")] public static extern IntPtr SetClipboardData(uint fmt, IntPtr data);
    [DllImport("kernel32.dll")] public static extern IntPtr GlobalAlloc(uint flags, UIntPtr bytes);
    [DllImport("kernel32.dll")] public static extern IntPtr GlobalLock(IntPtr h);
    [DllImport("kernel32.dll")] public static extern bool GlobalUnlock(IntPtr h);
    [DllImport("kernel32.dll")] public static extern uint GlobalSize(IntPtr h);

    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }

    public static List<string> Titles = new List<string>();

    public static List<string> ListWindows() {
        Titles = new List<string>();
        EnumWindows(delegate(IntPtr h, IntPtr l) {
            if (!IsWindowVisible(h)) return true;
            int len = GetWindowTextLength(h);
            if (len <= 0) return true;
            StringBuilder sb = new StringBuilder(len + 2);
            GetWindowText(h, sb, sb.Capacity);
            RECT r;
            GetWindowRect(h, out r);
            Titles.Add(h.ToInt64() + "\t" + sb.ToString() + "\t" + r.Left + "," + r.Top + "," + r.Right + "," + r.Bottom
                       + "\tmin=" + IsIconic(h) + "\tzoom=" + IsZoomed(h));
            return true;
        }, IntPtr.Zero);
        return Titles;
    }

    // CF_HDROP: 20-byte DROPFILES header + double-null-terminated wide-char path list.
    public static bool SetFileList(string[] files) {
        const uint CF_HDROP = 15;
        const uint GMEM_MOVEABLE = 0x0002;
        int bytes = 20;
        for (int i = 0; i < files.Length; i++) bytes += (files[i].Length + 1) * 2;
        bytes += 2;

        IntPtr hMem = GlobalAlloc(GMEM_MOVEABLE, (UIntPtr)bytes);
        if (hMem == IntPtr.Zero) return false;
        IntPtr p = GlobalLock(hMem);
        try {
            // pFiles = 20 (sizeof DROPFILES), pt = 0,0, fNC = 0, fWide = 1
            for (int i = 0; i < 20; i++) Marshal.WriteByte(p, i, 0);
            Marshal.WriteInt32(p, 0, 20);
            Marshal.WriteInt32(p, 12, 0);
            Marshal.WriteInt32(p, 16, 1);
            int off = 20;
            for (int i = 0; i < files.Length; i++) {
                byte[] b = Encoding.Unicode.GetBytes(files[i]);
                Marshal.Copy(b, 0, p + off, b.Length);
                off += b.Length;
                Marshal.WriteByte(p, off, 0);
                off += 1;
            }
            Marshal.WriteByte(p, off, 0);
            Marshal.WriteByte(p, off + 1, 0);
        } finally {
            GlobalUnlock(hMem);
        }
        if (!OpenClipboard(IntPtr.Zero)) return false;
        try {
            EmptyClipboard();
            if (SetClipboardData(CF_HDROP, hMem) == IntPtr.Zero) return false;
        } finally {
            CloseClipboard();
        }
        return true;
    }

    public static string GetText() {
        const uint CF_UNICODETEXT = 13;
        if (!OpenClipboard(IntPtr.Zero)) return "";
        try {
            IntPtr h = GetClipboardData(CF_UNICODETEXT);
            if (h == IntPtr.Zero) return "";
            IntPtr p = GlobalLock(h);
            if (p == IntPtr.Zero) return "";
            string s = Marshal.PtrToStringUni(p);
            GlobalUnlock(h);
            return s ?? "";
        } finally { CloseClipboard(); }
    }

    public static string GetFileList() {
        const uint CF_HDROP = 15;
        if (!OpenClipboard(IntPtr.Zero)) return "";
        try {
            IntPtr h = GetClipboardData(CF_HDROP);
            if (h == IntPtr.Zero) return "";
            IntPtr p = GlobalLock(h);
            if (p == IntPtr.Zero) return "";
            int count = Marshal.ReadInt32(p, 0);
            // DROPFILES: pFiles(0..4) pt.x(4..8) pt.y(8..12) fNC(12..16) fWide(16..20)
            int pFiles = Marshal.ReadInt32(p, 0);
            int q = pFiles;
            uint total = GlobalSize(h);
            List<string> outp = new List<string>();
            for (int i = 0; i < count && q < total; i++) {
                int len = 0;
                while (true) {
                    int ch = Marshal.ReadInt16(p, q + len * 2);
                    if (ch == 0) break;
                    len++;
                }
                outp.Add(Marshal.PtrToStringUni(p + q));
                q += (len + 1) * 2;
            }
            GlobalUnlock(h);
            return string.Join("\n", outp.ToArray());
        } finally { CloseClipboard(); }
    }
}
"@

function Get-TargetWindow {
    param([string]$Match)
    $lines = [U32]::ListWindows()
    $hit = $null
    foreach ($l in $lines) {
        $f = $l -split "`t"
        if ($f[1] -like "*$Match*") { $hit = $f; break }
    }
    if (-not $hit) {
        Write-Output "NOWINDOW: no visible window title contains [$Match]"
        Write-Output ("WINDOWS:" + [Environment]::NewLine + ($lines -join [Environment]::NewLine))
        exit 2
    }
    return [IntPtr]::new([int64]$hit[0])
}

function Invoke-Focus {
    param([IntPtr]$H)
    # Alt tap unlocks SetForegroundWindow; without it Windows refuses the focus change.
    [U32]::keybd_event(0x12, 0, 0, [IntPtr]::Zero)
    [U32]::keybd_event(0x12, 0, 2, [IntPtr]::Zero)
    [U32]::BringWindowToTop($H) | Out-Null
    [U32]::SetForegroundWindow($H) | Out-Null
    Start-Sleep -Milliseconds 250
}

function Save-Screen {
    param([string]$File, [int]$X0, [int]$Y0, [int]$W, [int]$H)
    $bmp = New-Object System.Drawing.Bitmap($W, $H)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($X0, $Y0, 0, 0, (New-Object System.Drawing.Size($W, $H)))
    $g.Dispose()
    $bmp.Save($File, [System.Drawing.Imaging.ImageFormat]::Png)
    $bmp.Dispose()
    Write-Output "SHOT: $File"
}

Start-Sleep -Milliseconds $WaitMs

switch ($Action) {
    'list' {
        foreach ($l in [U32]::ListWindows()) { Write-Output $l }
    }
    'focus' {
        $h = Get-TargetWindow $Title
        Invoke-Focus $h
        Write-Output "FOCUSED"
    }
    'maximize' {
        $h = Get-TargetWindow $Title
        if (-not [U32]::IsZoomed($h)) { [U32]::ShowWindow($h, 3) | Out-Null }
        Invoke-Focus $h
        Write-Output "MAXIMIZED"
    }
    'restore' {
        $h = Get-TargetWindow $Title
        # Only un-maximize. ShowWindow(SW_RESTORE) on a maximized window would
        # also un-maximize it; on a minimized one it restores the old size.
        if ([U32]::IsZoomed($h)) { [U32]::ShowWindow($h, 9) | Out-Null }
        Invoke-Focus $h
        Write-Output "RESTORED"
    }
    'rect' {
        $h = Get-TargetWindow $Title
        $r = New-Object U32+RECT
        [U32]::GetWindowRect($h, [ref]$r) | Out-Null
        Write-Output ("RECT: {0},{1},{2},{3}" -f $r.Left, $r.Top, $r.Right, $r.Bottom)
    }
    'notop' {
        $h = Get-TargetWindow $Title
        $top = [IntPtr]::new(-1)
        $notop = [IntPtr]::new(-2)
        [U32]::SetWindowPos($h, $top, 0, 0, 0, 0, 0x0001 -bor 0x0002 -bor 0x0040) | Out-Null
        Start-Sleep -Milliseconds 200
        [U32]::SetWindowPos($h, $notop, 0, 0, 0, 0, 0x0001 -bor 0x0002 -bor 0x0040) | Out-Null
        Write-Output "NOTOP"
    }
    'shot' {
        $vs = [System.Windows.Forms.SystemInformation]::VirtualScreen
        Save-Screen -File $Out -X0 $vs.X -Y0 $vs.Y -W $vs.Width -H $vs.Height
    }
    'shotw' {
        $h = Get-TargetWindow $Title
        $r = New-Object U32+RECT
        [U32]::GetWindowRect($h, [ref]$r) | Out-Null
        Save-Screen -File $Out -X0 $r.Left -Y0 $r.Top -W ($r.Right - $r.Left) -H ($r.Bottom - $r.Top)
    }
    'click' {
        [U32]::SetCursorPos($X, $Y) | Out-Null
        Start-Sleep -Milliseconds 120
        [U32]::mouse_event(0x0002, 0, 0, 0, [IntPtr]::Zero)
        [U32]::mouse_event(0x0004, 0, 0, 0, [IntPtr]::Zero)
        Write-Output "CLICK: $X,$Y"
    }
    'move' {
        # hover only - used to make Gemini render the chip's remove button
        [U32]::SetCursorPos($X, $Y) | Out-Null
        Write-Output "MOVE: $X,$Y"
    }
    'move' {
        [U32]::SetCursorPos($X, $Y) | Out-Null
        Write-Output "MOVE: $X,$Y"
    }
    'paste' {
        [System.Windows.Forms.SendKeys]::SendWait('^v')
        Write-Output "PASTED"
    }
    'copyall' {
        [System.Windows.Forms.SendKeys]::SendWait('^a')
        Start-Sleep -Milliseconds 120
        [System.Windows.Forms.SendKeys]::SendWait('^c')
        Write-Output "COPIED"
    }
    'keys' {
        [System.Windows.Forms.SendKeys]::SendWait($Keys)
        Write-Output "KEYS: $Keys"
    }
    'scrollend' {
        [U32]::SetCursorPos($X, $Y) | Out-Null
        Start-Sleep -Milliseconds 80
        for ($i = 0; $i -lt $Count; $i++) {
            [U32]::mouse_event(0x0800, 0, 0, [uint32]4294967176, [IntPtr]::Zero)  # -120 = wheel down
            Start-Sleep -Milliseconds 40
        }
        Write-Output "SCROLLED: $Count"
    }
    'setfiles' {
        $files = $Path -split ';'
        [System.Windows.Forms.Clipboard]::SetFileDropList([string[]]$files)
        Write-Output ("SETFILES: {0}" -f $files.Count)
    }
    'settext' {
        $txt = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
        [System.Windows.Forms.Clipboard]::SetText($txt)
        Write-Output "SETTEXT"
    }
    'clip' {
        $txt = [U32]::GetText()
        [System.IO.File]::WriteAllText($Out, $txt, (New-Object System.Text.UTF8Encoding($true)))
        Write-Output ("CLIP: {0} chars -> {1}" -f $txt.Length, $Out)
    }
    'getclipfiles' {
        Write-Output ([U32]::GetFileList())
    }
    default {
        Write-Output "UNKNOWN ACTION: $Action"
        exit 1
    }
}
