<#
    motion-to-pptx . capture from a WPS slideshow

    Two modes:

      Beat mode (default)
        One screenshot per click, at the end of each beat.
        powershell -ExecutionPolicy Bypass -File scripts/verify_play.ps1 `
          -Pptx out\deck.pptx -OutDir qa\beats -Clicks 17

      Sample mode (-Schedule)
        For every beat, press Next once and take several screenshots at the
        offsets of a schedule.json written by check_timing.py. Writes
        samples.json next to the images; analyze_play.py turns it into numbers.
        powershell -ExecutionPolicy Bypass -File scripts/verify_play.ps1 `
          -Pptx out\deck.pptx -OutDir qa/beats -Schedule qa\schedule.json

        Iterating on one page? Jump straight to it:
          ... -Schedule qa\schedule.json -FromSlide 2 -ToSlide 2
        -FromBeat 3 starts at the third beat of that slide. Use
        analyze_play.py --merge <old report> to keep the other pages' results.

    Notes (measured on WPS, see references/wps-pitfalls.md):
      * PrintWindow can occasionally advance the click sequence by one beat.
        Compare each frame with the expected beat; re-open if frames shift.
      * View.Next() means "next animation beat", not "next slide".
      * The slideshow always starts at slide 1 (StartingSlide is ignored).
      * The bitmap is sized to the real window rect under DPI awareness; a
        fixed 1920x1080 bitmap resamples and clips the bottom of the slide.
      * WPS can float its show toolbar over the bottom ~100px, which is where
        captions live. SettleMs defaults to 3000 so it auto-hides first.

    This script is ASCII-only on purpose.
#>
param(
    [Parameter(Mandatory = $true)][string]$Pptx,
    [Parameter(Mandatory = $true)][string]$OutDir,
    [int]$Clicks = 0,
    [string]$Schedule = '',
    [int]$FromSlide = 0,
    [int]$FromBeat = 1,
    [int]$ToSlide = 0,
    [double]$Scale = 1.0,
    [string]$Format = '',
    [int]$JpegQuality = 92,
    [int]$SettleMs = 3000,
    [int]$ClickDelayMs = 1200,
    [int]$Width = 0,
    [int]$Height = 0,
    [string]$WindowTitleLike = '*Slide Show*'
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public class MTPWin {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  public struct RECT { public int L, T, R, B; }
  public static List<IntPtr> Top() {
    var res = new List<IntPtr>();
    EnumWindows((h, l) => { if (IsWindowVisible(h)) res.Add(h); return true; }, IntPtr.Zero);
    return res;
  }
}
"@

# Without DPI awareness GetWindowRect reports virtualized coordinates and the
# captured bitmap would be resampled, clipping the bottom of the slide.
[void][MTPWin]::SetProcessDPIAware()

$Pptx = (Resolve-Path -LiteralPath $Pptx).Path
if ($Schedule -ne '') { $Schedule = (Resolve-Path -LiteralPath $Schedule).Path }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path

$app = $null
$pres = $null
try {
    $app = New-Object -ComObject KWPP.Application
    $app.Visible = $true
    try { while ($app.SlideShowWindows.Count -gt 0) { $app.SlideShowWindows.Item(1).View.Exit() } } catch { }

    $pres = $app.Presentations.Open($Pptx, $true, $false, $false)
    $pres.SlideShowSettings.ShowType = 1
    $null = $pres.SlideShowSettings.Run()
    Start-Sleep -Milliseconds ($SettleMs + 300)

    $best = [IntPtr]::Zero
    $bestArea = 0
    foreach ($h in [MTPWin]::Top()) {
        $r = New-Object MTPWin+RECT
        [void][MTPWin]::GetWindowRect($h, [ref]$r)
        $w = $r.R - $r.L
        $hh = $r.B - $r.T
        $sb = New-Object System.Text.StringBuilder 256
        [void][MTPWin]::GetWindowText($h, $sb, 256)
        $t = $sb.ToString()
        if ($w -gt 800 -and $hh -gt 500 -and ($t -like $WindowTitleLike)) {
            if ($w * $hh -gt $bestArea) { $bestArea = $w * $hh; $best = $h }
        }
    }
    if ($best -eq [IntPtr]::Zero) { throw "slideshow window not found (title like $WindowTitleLike)" }

    # Maximize so the windowed-show toolbar and the taskbar cannot clip the
    # bottom of the slide (captions live there).
    [void][MTPWin]::ShowWindow($best, 3)   # SW_MAXIMIZE
    Start-Sleep -Milliseconds 600
    $wr = New-Object MTPWin+RECT
    [void][MTPWin]::GetWindowRect($best, [ref]$wr)
    $capW = if ($Width -gt 0) { $Width } else { $wr.R - $wr.L }
    $capH = if ($Height -gt 0) { $Height } else { $wr.B - $wr.T }
    if ($Scale -le 0 -or $Scale -gt 1) { $Scale = 1.0 }
    $ext = if ($Format -ne '') { $Format.ToLower() } elseif ($Schedule -ne '') { 'jpg' } else { 'png' }
    if ($ext -ne 'png' -and $ext -ne 'jpg') { $ext = 'png' }
    $outW = [int][Math]::Round($capW * $Scale)
    $outH = [int][Math]::Round($capH * $Scale)

    $jpegCodec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() |
        Where-Object { $_.MimeType -eq 'image/jpeg' } | Select-Object -First 1
    $jpegParams = New-Object System.Drawing.Imaging.EncoderParameters 1
    $jpegParams.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter `
        ([System.Drawing.Imaging.Encoder]::Quality), ([long]$JpegQuality)

    # One reusable full-size buffer: PrintWindow always draws the window at
    # its native size, so a smaller buffer would clip instead of scale.
    $full = New-Object System.Drawing.Bitmap $capW, $capH
    $fullG = [System.Drawing.Graphics]::FromImage($full)

    function Grab([string]$rel) {
        $path = Join-Path $OutDir $rel
        $dir = Split-Path -Parent $path
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
        $fullG.Clear([System.Drawing.Color]::Black)
        $hdc = $fullG.GetHdc()
        [void][MTPWin]::PrintWindow($best, $hdc, 2)
        $fullG.ReleaseHdc($hdc)
        $scaled = New-Object System.Drawing.Bitmap $outW, $outH
        $sg = [System.Drawing.Graphics]::FromImage($scaled)
        $sg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $sg.DrawImage($full, 0, 0, $outW, $outH)
        $sg.Dispose()
        if ($ext -eq 'jpg') {
            $scaled.Save($path, $jpegCodec, $jpegParams)
        }
        else {
            $scaled.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
        }
        $scaled.Dispose()
        return $path
    }

    $view = $app.SlideShowWindows.Item(1).View

    if ($Schedule -ne '') {
        $plan = Get-Content -LiteralPath $Schedule -Raw | ConvertFrom-Json
        $all = @($plan.beats)

        # Partial mode: skip straight to one slide / beat without capturing the
        # earlier ones. Every schedule entry is exactly one View.Next(), so a
        # burst of Next() calls lands on the same state the long run would.
        $partial = $null
        $startIdx = 0
        if ($FromSlide -gt 0) {
            if ($ToSlide -le 0) { $ToSlide = $FromSlide }
            if ($ToSlide -lt $FromSlide) { throw "ToSlide ($ToSlide) is before FromSlide ($FromSlide)" }
            $startIdx = -1
            for ($i = 0; $i -lt $all.Count; $i++) {
                $b = $all[$i]
                if ($b.kind -ne 'transition' -and [int]$b.slideIndex -eq ($FromSlide - 1) -and
                    [int]$b.beatIndex -eq ($FromBeat - 1)) { $startIdx = $i; break }
            }
            if ($startIdx -lt 0) { throw "schedule has no slide $FromSlide beat $FromBeat" }
            $partial = [ordered]@{
                fromSlide = $FromSlide
                fromBeat  = $FromBeat
                toSlide   = $ToSlide
                method    = 'goto'
            }
        }
        if ($startIdx -gt 0) {
            # Jump to the target slide directly. Counting Next() presses is
            # unreliable: a click that lands while an animation is still
            # running is consumed by that animation, so a burst under-advances.
            $jumped = $false
            try {
                $view.GotoSlide($FromSlide)
                $jumped = $true
            }
            catch {
                Write-Host ("GotoSlide failed: " + $_.Exception.Message + " - stepping with waits")
            }
            if ($jumped) {
                Start-Sleep -Milliseconds 800
                # FromBeat > 1: advance within the slide, waiting out each beat.
                for ($b = 1; $b -lt $FromBeat; $b++) {
                    $view.Next()
                    $dur = 0.6
                    foreach ($x in $all) {
                        if ($x.kind -ne 'transition' -and [int]$x.slideIndex -eq ($FromSlide - 1) -and
                            [int]$x.beatIndex -eq ($b - 1)) { $dur = [double]$x.duration; break }
                    }
                    Start-Sleep -Milliseconds ([int](($dur + 0.15) * 1000))
                }
                Write-Host ("jumped to slide {0} beat {1}" -f $FromSlide, $FromBeat)
            }
            else {
                # Fallback: replay every entry before the target, waiting out
                # each animation so no click is swallowed.
                for ($k = 0; $k -lt $startIdx; $k++) {
                    $view.Next()
                    Start-Sleep -Milliseconds ([int](([double]$all[$k].duration + 0.15) * 1000))
                }
                Write-Host ("stepped through {0} clicks to slide {1} beat {2}" -f $startIdx, $FromSlide, $FromBeat)
            }
        }
        $endIdx = $all.Count - 1
        if ($ToSlide -gt 0) {
            $endIdx = $startIdx
            for ($i = $all.Count - 1; $i -ge $startIdx; $i--) {
                if ([int]$all[$i].slideIndex -le ($ToSlide - 1)) { $endIdx = $i; break }
            }
        }
        $beats = @($all[$startIdx..$endIdx])

        Grab ('beat-00/initial.' + $ext)
        $script:samples = [ordered]@{
            version     = 1
            pptx        = $Pptx
            schedule    = $Schedule
            partial     = $partial
            capture     = [ordered]@{ width = $outW; height = $outH; sourceWidth = $capW; sourceHeight = $capH }
            startedAt   = (Get-Date).ToString('o')
            beats       = @()
        }
        $samplesPath = Join-Path $OutDir 'samples.json'

        # WPS sometimes dies mid-show ("RPC server unavailable"). Flushing after
        # every beat keeps the frames already measured: a crashed run leaves a
        # samples.json the analyzer can read and --merge can extend, instead of
        # losing the whole pass.
        function Save-Samples() {
            $jsonText = $script:samples | ConvertTo-Json -Depth 8
            $utf8 = New-Object System.Text.UTF8Encoding $false
            [System.IO.File]::WriteAllText($samplesPath, $jsonText, $utf8)
        }
        Save-Samples
        for ($i = 0; $i -lt $beats.Count; $i++) {
            $beat = $beats[$i]
            $n = [int]$beat.index + 1
            if ($beat.kind -eq 'transition') {
                # Advancing past a slide's last animation consumes a click.
                $view.Next()
                Start-Sleep -Milliseconds 300
                $tname = ('transition-{0:D2}.' -f $n) + $ext
                $null = Grab $tname
                $samples.beats += [ordered]@{
                    index      = $n
                    kind       = 'transition'
                    slide      = $beat.slide
                    slideIndex = $beat.slideIndex
                    beat       = ''
                    shots      = @()
                }
                Save-Samples
                Write-Host ("entry {0}: slide transition -> {1}" -f $n, $beat.slide)
                continue
            }
            $view.Next()
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $shots = @()
            $k = 0
            foreach ($off in @($beat.offsets)) {
                $targetMs = [double]$off * 1000.0
                while ($sw.Elapsed.TotalMilliseconds -lt $targetMs) {
                    $left = [int][Math]::Max(1, $targetMs - $sw.Elapsed.TotalMilliseconds)
                    Start-Sleep -Milliseconds ([Math]::Min($left, 20))
                }
                $atMs = [int][Math]::Round($sw.Elapsed.TotalMilliseconds)
                $rel = ('beat-{0:D2}/s{1:D2}.' -f $n, $k) + $ext
                $null = Grab $rel
                $shots += [ordered]@{
                    file     = $rel.Replace('\', '/')
                    offsetMs = $atMs
                    lateMs   = [int][Math]::Max(0, $atMs - $targetMs)
                }
                $k++
            }
            $report = [ordered]@{
                index           = $n
                slide           = $beat.slide
                slideIndex      = $beat.slideIndex
                beatIndex       = $beat.beatIndex
                beat            = $beat.beat
                plannedDuration = $beat.duration
                shots           = $shots
            }
            $samples.beats += $report
            Save-Samples
            Write-Host ("beat {0}/{1}: entry {2}, {3} shots, last {4}ms" -f ($i + 1), $beats.Count, $n, $shots.Count, $shots[$shots.Count - 1].offsetMs)
        }
        Save-Samples
        Write-Host ("samples: " + $samplesPath)
    }
    else {
        Grab 'beat-00.png'
        $n = if ($Clicks -gt 0) { $Clicks } else { 0 }
        if ($Clicks -le 0) {
            Write-Host 'Clicks not given: capturing the opening frame only.'
            Write-Host 'Pass -Clicks <n> to walk the beat sequence.'
        }
        for ($i = 1; $i -le $n; $i++) {
            $view.Next()
            Start-Sleep -Milliseconds $ClickDelayMs
            $null = Grab ('beat-{0:D2}.png' -f $i)
            Write-Host ("captured beat-{0:D2}.png" -f $i)
        }
    }

    $fullG.Dispose()
    $full.Dispose()
}
catch {
    Write-Host ("ERROR: " + $_.Exception.Message)
    exit 1
}
finally {
    try { if ($app -and $app.SlideShowWindows.Count -gt 0) { $app.SlideShowWindows.Item(1).View.Exit() } } catch { }
    try { if ($pres) { $pres.Close() } } catch { }
    try { if ($app) { $app.Quit() } } catch { }
}
Write-Host 'done'
