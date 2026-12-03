$exts = @('.py', '.json', '.txt', '.md', '.yaml', '.yml', '.toml', '.ini', '.ps1', '.bat')
$root = (Get-Location).Path + '\'
Get-ChildItem -Recurse -File | Where-Object { 
    $exts -contains $_.Extension.ToLower() -and 
    $_.Name -notin @('proyecto_completo.md', 'proyecto_completo.txt', '__init__.py', 'exportar.ps1') -and 
    $_.Length -gt 0 -and
    $_.FullName -notmatch '\\(\.git|venv|\.venv|env|__pycache__|\.vscode|\.idea|node_modules|dist|build|logs|data)\\' 
} | ForEach-Object { 
    $rel = $_.FullName.Replace($root, '')
    $lang = $_.Extension.TrimStart('.')
    $content = (Get-Content $_.FullName -Raw -Encoding UTF8).Trim()
    "### $rel`n``````$lang`n$content`n```````n"
} | Out-File -FilePath "proyecto_completo.md" -Encoding utf8