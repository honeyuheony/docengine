# Office가 설치된 Windows PC에서 사람이 직접 실행해 오피스 표본의 정답 PDF를 만든다(TH-05·06·07·12).
# 예약 작업이나 서비스로 돌리지 않는다. 무인 실행에는 Microsoft 365 Unattended 사용권이 필요하다(전제 P-04).
# 쓰는 법: 묶음 zip을 푼 폴더에서  powershell -ExecutionPolicy Bypass -File export_pdf.ps1
# 검증 안 됨: 이 스크립트는 PowerShell이 없는 리눅스에서 작성했고 Windows에서 실행해 보지 않았다.
param(
    [string]$Source = (Join-Path $PSScriptRoot "samples"),
    [string]$Output = (Join-Path $PSScriptRoot "pdf")
)

$ErrorActionPreference = "Stop"
$ForceDisableMacros = 3   # msoAutomationSecurityForceDisable
$WordPdf = 17             # wdExportFormatPDF
$PowerPointPdf = 32       # ppSaveAsPDF
$ExcelPdf = 0             # xlTypePDF

New-Item -ItemType Directory -Force -Path $Output | Out-Null
$log = Join-Path $Output "export-log.csv"
"relative_path,status,seconds,pdf_bytes,error" | Out-File -FilePath $log -Encoding utf8

# 경고 창 끄기 값이 앱마다 다르다: wdAlertsNone 0, ppAlertsNone 1, Excel은 $false.
$alertsOff = @{ "word" = 0; "powerpoint" = 1; "excel" = $false }

function New-OfficeApp([string]$kind, [string]$progId) {
    $app = New-Object -ComObject $progId
    $app.AutomationSecurity = $ForceDisableMacros
    $app.DisplayAlerts = $alertsOff[$kind]
    return $app
}

function Export-One($app, [string]$kind, [string]$path, [string]$pdf) {
    switch ($kind) {
        "word" {
            $doc = $app.Documents.Open($path, $false, $true, $false)
            try { $doc.ExportAsFixedFormat($pdf, $WordPdf) } finally { $doc.Close(0) }
        }
        "powerpoint" {
            $deck = $app.Presentations.Open($path, -1, 0, 0)
            try { $deck.SaveAs($pdf, $PowerPointPdf) } finally { $deck.Close() }
        }
        "excel" {
            $book = $app.Workbooks.Open($path, 0, $true)
            try { $book.ExportAsFixedFormat($ExcelPdf, $pdf) } finally { $book.Close($false) }
        }
    }
}

$kinds = @{ ".docx" = "word"; ".doc" = "word"; ".pptx" = "powerpoint"; ".ppt" = "powerpoint"; ".xlsx" = "excel" }
$progIds = @{ "word" = "Word.Application"; "powerpoint" = "PowerPoint.Application"; "excel" = "Excel.Application" }
$apps = @{}
$files = Get-ChildItem -Path $Source -Recurse -File | Where-Object { $kinds.ContainsKey($_.Extension.ToLower()) }
foreach ($file in $files) {
    $relative = $file.FullName.Substring($Source.Length).TrimStart("\")
    $pdf = Join-Path $Output ($relative + ".pdf")
    New-Item -ItemType Directory -Force -Path (Split-Path $pdf) | Out-Null
    $kind = $kinds[$file.Extension.ToLower()]
    $started = Get-Date
    try {
        if (-not $apps.ContainsKey($kind)) { $apps[$kind] = New-OfficeApp $kind $progIds[$kind] }
        Export-One $apps[$kind] $kind $file.FullName $pdf
        $bytes = (Get-Item $pdf).Length
        $seconds = [math]::Round(((Get-Date) - $started).TotalSeconds, 1)
        $row = '"{0}",ok,{1},{2},' -f $relative, $seconds, $bytes
    } catch {
        # 문서 하나가 실패해도 나머지를 계속한다. 실패한 앱은 닫고 다음 문서에서 새로 띄운다.
        $message = ($_.Exception.Message -replace '[",\r\n{}]', ' ')
        $seconds = [math]::Round(((Get-Date) - $started).TotalSeconds, 1)
        $row = '"{0}",failed,{1},0,"{2}"' -f $relative, $seconds, $message
        if ($apps.ContainsKey($kind)) { try { $apps[$kind].Quit() } catch {}; $apps.Remove($kind) }
    }
    $row | Out-File -FilePath $log -Append -Encoding utf8
    Write-Host $row
}
foreach ($app in $apps.Values) { try { $app.Quit() } catch {} }

# 정답의 재현 조건: Office 판과 설치된 글꼴 목록.
$environment = @{
    office = @{}
    windows = [System.Environment]::OSVersion.VersionString
    fonts = @()
    exported_at = (Get-Date).ToString("o")
}
foreach ($kind in $progIds.Keys) {
    try { $app = New-Object -ComObject $progIds[$kind]; $environment.office[$kind] = $app.Version; $app.Quit() } catch {}
}
Add-Type -AssemblyName System.Drawing
$environment.fonts = (New-Object System.Drawing.Text.InstalledFontCollection).Families | ForEach-Object { $_.Name }
$environment | ConvertTo-Json -Depth 3 | Out-File -FilePath (Join-Path $Output "environment.json") -Encoding utf8
Write-Host "끝: $Output 폴더를 통째로 docengine 기계의 data/office-truth/returned/ 아래로 옮긴다."
