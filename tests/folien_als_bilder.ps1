# PP1: Folien einer .pptx mit dem installierten PowerPoint als PNG speichern (Sichtprüfung: oeffnet die Datei ohne Reparatur?)
# Aufruf: powershell -File tests\folien_als_bilder.ps1 -Datei <x.pptx> -Ordner <Zielordner>
param([Parameter(Mandatory = $true)][string]$Datei, [Parameter(Mandatory = $true)][string]$Ordner, [int]$Breite = 1600)
$ErrorActionPreference = 'Stop'
$Datei = (Resolve-Path $Datei).Path
New-Item -ItemType Directory -Force $Ordner | Out-Null
$Ordner = (Resolve-Path $Ordner).Path
$lief = [bool](Get-Process POWERPNT -ErrorAction SilentlyContinue)
$app = New-Object -ComObject PowerPoint.Application
try {
    # nur lesend, ohne Fenster: Open(FileName, ReadOnly, Untitled, WithWindow)
    $pres = $app.Presentations.Open($Datei, -1, 0, 0)
    try {
        $hoehe = [int]($Breite * $pres.PageSetup.SlideHeight / $pres.PageSetup.SlideWidth)
        $i = 0
        foreach ($folie in $pres.Slides) {
            $i++
            $folie.Export((Join-Path $Ordner ('folie_{0:D2}.png' -f $i)), 'PNG', $Breite, $hoehe)
        }
        "$i Folien nach $Ordner"
    }
    finally { $pres.Close() }
}
finally {
    # ein schon vom Anwender geoeffnetes PowerPoint nie beenden
    if (-not $lief -and $app.Presentations.Count -eq 0) { $app.Quit() }
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
