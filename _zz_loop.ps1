$tools = "D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\_tools"
$out = "D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\_bisect_log.txt"
"" | Out-File -FilePath $out -Encoding utf8
for ($i = 0; $i -lt 22; $i++) {
    $null = & python "$tools\zz_bisect.py" $i 1 2>&1
    $r = & powershell -ExecutionPolicy Bypass -File "D:\0.computer\1.Python\ppt-helper\_zz_open.ps1" `
            -Deck "D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\out\_test.pptx" 2>&1 | Select-Object -Last 1
    $line = ("idx={0,2}  {1}" -f $i, $r)
    $line | Out-File -FilePath $out -Append -Encoding utf8
}
"done" | Out-File -FilePath $out -Append -Encoding utf8
