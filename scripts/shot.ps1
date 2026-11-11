param(
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Title = "*sim_sdl"
)

# Capture an LVGL simulator window to a PNG, independent of what is on top
# of it (PrintWindow renders the window's own content).
#
# NOTE: PW_RENDERFULLCONTENT paints the WHOLE window (title bar included)
# into a DC sized for the client area, so the picture would be shifted down
# by the title bar and the bottom of the LCD would be cut off. We therefore
# capture the window rect and crop the client area out of it.

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class Cap {
  public delegate bool Cb(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(Cb c, IntPtr l);
  [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern IntPtr GetDC(IntPtr h);
  [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr h, IntPtr dc);
  public struct RECT { public int Left, Top, Right, Bottom; }
  public struct POINT { public int X, Y; }
}
"@

$hit = [IntPtr]::Zero
$cb = [Cap+Cb]{
    param($h, $l)
    $sb = New-Object System.Text.StringBuilder 512
    [Cap]::GetWindowText($h, $sb, 512) | Out-Null
    if ($sb.ToString() -like $Title) { $script:hit = $h; return $false }
    return $true
}
[Cap]::EnumWindows($cb, [IntPtr]::Zero) | Out-Null
if ($hit -eq [IntPtr]::Zero) { Write-Error "window '$Title' not found"; exit 1 }

$cr = New-Object Cap+RECT
[Cap]::GetClientRect($hit, [ref]$cr) | Out-Null
$w = $cr.Right
$h = $cr.Bottom

$wr = New-Object Cap+RECT
[Cap]::GetWindowRect($hit, [ref]$wr) | Out-Null
$ww = $wr.Right - $wr.Left
$wh = $wr.Bottom - $wr.Top

$org = New-Object Cap+POINT
[Cap]::ClientToScreen($hit, [ref]$org) | Out-Null
$cropX = $org.X - $wr.Left
$cropY = $org.Y - $wr.Top

$full = New-Object System.Drawing.Bitmap $ww, $wh
$gf = [System.Drawing.Graphics]::FromImage($full)
$dcf = [Cap]::GetDC($hit)
[Cap]::PrintWindow($hit, $gf.GetHdc(), 2) | Out-Null   # PW_RENDERFULLCONTENT
$gf.ReleaseHdc()
[Cap]::ReleaseDC($hit, $dcf) | Out-Null
$gf.Dispose()

$bmp = New-Object System.Drawing.Bitmap $w, $h
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.DrawImage($full, (New-Object System.Drawing.Rectangle 0, 0, $w, $h),
             (New-Object System.Drawing.Rectangle $cropX, $cropY, $w, $h),
             [System.Drawing.GraphicsUnit]::Pixel)
$g.Dispose()
$full.Dispose()
$bmp.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output ("saved $Out ($w x $h)")
