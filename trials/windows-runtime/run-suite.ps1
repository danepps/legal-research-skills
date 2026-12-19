# Runs the skills' suite against one carried Python on a GitHub Windows machine.
# Called by .github/workflows/windows-runtime-trial.yml; not meant for a user's PC (it renames
# py.exe in C:\Windows and changes the long-path setting, which only a throwaway machine allows).
#
#   pwsh run-suite.ps1 -Form pbs|pbs-pyc|embed|embed-nopth -Place plain|noreg|odd|long0|long1 -Carried <folder>
#                      -Repo <checkout> -Out <results folder> -HelperPy <python.exe> [-Writable] [-Extras]
#
# -Writable: run the suite once with the carried folder writable before sealing it.
# -Extras: also run the PDF tools on the sample PDFs, the uv checks and the DLL and signature checks.
param(
  [Parameter(Mandatory)] [string] $Form,
  [Parameter(Mandatory)] [string] $Place,
  [Parameter(Mandatory)] [string] $Carried,
  [Parameter(Mandatory)] [string] $Repo,
  [Parameter(Mandatory)] [string] $Out,
  [Parameter(Mandatory)] [string] $HelperPy,
  [switch] $Writable,
  [switch] $Extras
)
$ErrorActionPreference = 'Continue'
$tools = Join-Path $Repo 'trials/windows-runtime/tools'
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$status = [ordered]@{ form = $Form; place = $Place; steps = [ordered]@{}; suite_logs = [ordered]@{} }

function Step([string] $name, [scriptblock] $body) {
  $t = Get-Date
  $global:LASTEXITCODE = 0
  Write-Host "::group::$name"
  & $body
  $code = $LASTEXITCODE
  Write-Host "::endgroup::"
  Write-Host "$name -> exit $code"
  $status.steps[$name] = [ordered]@{ exit = $code; seconds = [int]((Get-Date) - $t).TotalSeconds }
}

# ---- where the app folder goes ----------------------------------------------------------
$tmp = $env:RUNNER_TEMP
switch ($Place) {
  'plain' { $base = Join-Path $tmp 'app' }
  'noreg' { $base = Join-Path $tmp 'app' }
  'odd'   { $base = Join-Path $tmp "Program Files $([char]0x00DC)n$([char]0x00EF)c$([char]0x00F8)d$([char]0x00E9) $([char]0x540D)$([char]0x524D)\App $([char]0x03A9)" }
  default {
    # exactly 201 characters: the shortest path 'over 200'
    $base = Join-Path $tmp 'deep'
    while ($base.Length -lt 170) { $base = Join-Path $base 'long-path-segment-0123456789' }
    $base = Join-Path $base ('x' * (200 - $base.Length))
  }
}
$status.base = $base
$status.base_len = $base.Length
$rt = Join-Path $base 'runtime'
$skills = Join-Path $base 'skills'
$srcForm = switch ($Form) { 'embed-nopth' { 'embed' } 'pbs-pyc' { 'pbs' } default { $Form } }

# ---- the long-path setting (read at the start of each process) --------------------------
$lpKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem'
$lpBefore = (Get-ItemProperty $lpKey -Name LongPathsEnabled -ErrorAction Ignore).LongPathsEnabled
if ($Place -eq 'long0') { Set-ItemProperty $lpKey -Name LongPathsEnabled -Value 0 -Type DWord }
if ($Place -eq 'long1') { Set-ItemProperty $lpKey -Name LongPathsEnabled -Value 1 -Type DWord }
$status.longpaths = "before $lpBefore, now $((Get-ItemProperty $lpKey -Name LongPathsEnabled -ErrorAction Ignore).LongPathsEnabled)"

Step 'copy' {
  & $HelperPy (Join-Path $tools 'manifest.py') copy (Join-Path $Carried $srcForm) $rt
  & $HelperPy (Join-Path $tools 'manifest.py') copy $Repo $skills --skip .git --skip __pycache__
}
$py = Join-Path $rt 'python\python.exe'
# pbs-pyc: the bytecode python-build-standalone ships records its build time, not the
# sources' time in the archive, so Python takes every file as stale. Here it is made again,
# as an installer or build step could, in the form Python never checks against the source.
if ($Form -eq 'pbs-pyc') {
  Step 'compileall' { & $py -B -m compileall -q -j 0 --invalidation-mode unchecked-hash (Join-Path $rt 'python\Lib') }
}
$m0 = Get-ChildItem -LiteralPath $rt -Recurse -File | Measure-Object Length -Sum
$status.runtime_size = "$($m0.Count) files, $($m0.Sum) bytes"
Write-Host "carried folder: $($status.runtime_size)"
# Snapshots of the folder as carried, before any Python runs from it
& $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-0.json')
& $HelperPy (Join-Path $tools 'manifest.py') snap $skills (Join-Path $Out 'snap-skills-0.json')
if ($Form -eq 'embed-nopth') {
  Get-ChildItem -LiteralPath (Join-Path $rt 'python') -Filter '*._pth' | Rename-Item -NewName { $_.Name + '.off' }
}

# ---- noreg: hide the Pythons registered in the registry (PEP 514 keys), which a Python with
# no ._pth file may read to find a standard library
if ($Place -eq 'noreg') {
  foreach ($k in 'HKLM:\SOFTWARE\Python', 'HKLM:\SOFTWARE\WOW6432Node\Python', 'HKCU:\SOFTWARE\Python') {
    if (Test-Path $k) { Rename-Item -Path $k -NewName 'Python-hidden-by-trial'; Write-Host "registry key hidden: $k" }
  }
}
$status.registry_pythons = @(foreach ($k in 'HKLM:\SOFTWARE\Python\PythonCore', 'HKCU:\SOFTWARE\Python\PythonCore') {
  if (Test-Path $k) { Get-ChildItem $k | ForEach-Object { "$k\$($_.PSChildName)" } }
})
Write-Host "registered Pythons: $($status.registry_pythons -join ', ')"

# ---- PATH: no Python but the carried one --------------------------------------------------
foreach ($f in 'C:\Windows\py.exe', 'C:\Windows\pyw.exe') {
  if (Test-Path -LiteralPath $f) { Rename-Item -LiteralPath $f -NewName ((Split-Path $f -Leaf) + '.off'); Write-Host "renamed $f" }
}
$sep = [IO.Path]::PathSeparator
$keep = foreach ($d in ($env:PATH -split $sep)) {
  if (-not $d) { continue }
  $hit = Get-ChildItem -LiteralPath $d -File -ErrorAction Ignore |
    Where-Object { $_.Name -match '^(python3?(\.\d+)?|pythonw|py|pyw)\.exe$' }
  if ($hit -or $d -match 'WindowsApps' -or $d -match 'hostedtoolcache\\windows\\Python') {
    Write-Host "taken off PATH (holds Python): $d"
  } else { $d }
}
foreach ($v in 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'PYTHONUSERBASE', 'pythonLocation', 'Python_ROOT_DIR', 'Python2_ROOT_DIR', 'Python3_ROOT_DIR', 'PKG_CONFIG_PATH') {
  Remove-Item "Env:$v" -ErrorAction Ignore
}
$env:PATH = ((@((Join-Path $rt 'python'), (Join-Path $rt 'poppler\bin'), (Join-Path $rt 'uv')) + $keep) -join $sep)
$env:RUN_TESTS_TAIL_LINES = '300'
$env:PYTHONIOENCODING = $null
$found = foreach ($n in 'python', 'python3', 'py', 'pdftotext', 'pdfinfo', 'uv', 'uvx') {
  "$n -> $(@(Get-Command $n -All -CommandType Application -ErrorAction Ignore).Source -join '; ')"
}
$found | Write-Host
$status.commands = $found
$status.python_info = (& $py -X utf8 -c "import sys, os; print(sys.version.split()[0], sys.executable, 'flags.isolated=%d safe_path=%d' % (sys.flags.isolated, sys.flags.safe_path), 'path=', sys.path, 'site=', 'site' in sys.modules, 'venv=', __import__('importlib.util').util.find_spec('venv') is not None, 'ensurepip=', __import__('importlib.util').util.find_spec('ensurepip') is not None, 'pip=', __import__('importlib.util').util.find_spec('pip') is not None, 'tkinter=', __import__('importlib.util').util.find_spec('tkinter') is not None)" 2>&1) -join ' '
Write-Host "carried python: $($status.python_info)"
# Each module a skill script imports from the standard library, tried in the carried Python.
$status.imports = (& $py -X utf8 -c "import importlib.util, sys; bad=[]; [bad.append(m) for m in ['ssl','sqlite3','ctypes','lzma','bz2','zlib','hashlib','json','urllib.request','xml.etree.ElementTree','zipfile','tarfile','unittest','unittest.mock','tempfile','subprocess','concurrent.futures','email','html.parser','csv','decimal','venv','ensurepip','pip','idlelib','tkinter','pydoc','doctest'] if not importlib.util.find_spec(m)]; print('missing:', bad)" 2>&1) -join ' '
Write-Host "imports: $($status.imports)"
# A path over 260 characters opened without the \\?\ prefix: works only where long paths are on.
$status.long_path_probe = (& $py -X utf8 -c "import os,sys,tempfile; d=os.path.join(os.environ['RUNNER_TEMP'], 'lp-' + 'x'*120, 'y'*120); p=os.path.join(d, 'z.txt'); print(len(p), end=' ');
try:
    os.makedirs(d, exist_ok=True); open(p, 'w', encoding='utf-8').close(); print('created')
except OSError as e: print('refused', e)" 2>&1) -join ' '
Write-Host "long path probe: $($status.long_path_probe)"
& $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-p.json')
& $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-0.json') (Join-Path $Out 'snap-p.json') (Join-Path $Out 'diff-probes.json')

# ---- the suite ------------------------------------------------------------------------------
$runTests = Join-Path $skills 'run_tests.py'
$m = Join-Path $tools 'manifest.py'
if ($Writable) {
  Step 'suite-writable' { & $HelperPy $m tee (Join-Path $Out 'suite-writable.txt') $py $runTests }
  $status.suite_logs['writable'] = 'suite-writable.txt'
  & $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-1.json')
  & $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-0.json') (Join-Path $Out 'snap-1.json') (Join-Path $Out 'diff-writable.json')
  # uv before the folder is sealed, to tell a failure caused by the seal from one that is not
  $pdfU = Join-Path $tmp "work-$Form-$Place-unsealed-pdf"
  & $py (Join-Path $tools 'samples.py') --repo $skills --work $pdfU --out (Join-Path $Out 'pdf-unsealed.json') --bin (Join-Path $rt 'poppler\bin') | Out-Null
  Step 'uv-unsealed' { & $py (Join-Path $tools 'uvcheck.py') --uv (Join-Path $rt 'uv') --python $py --repo $skills --pdf (Join-Path $pdfU 'crop.pdf') --work (Join-Path $tmp "work-$Form-$Place-unsealed-uv") --out (Join-Path $Out 'uv-unsealed.json') }
  & $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-1u.json')
  & $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-1.json') (Join-Path $Out 'snap-1u.json') (Join-Path $Out 'diff-uv-unsealed.json')
}
# Put the folder back as carried before sealing, so the sealed run starts from the same files.
foreach ($n in 'diff-probes.json', 'diff-writable.json', 'diff-uv-unsealed.json') {
  $p = Join-Path $Out $n
  if (Test-Path -LiteralPath $p) {
    $d = Get-Content -LiteralPath $p -Raw -Encoding utf8 | ConvertFrom-Json
    foreach ($f in $d.added_files) { Remove-Item -LiteralPath ('\\?\' + (Join-Path $rt ($f -replace '/', '\'))) -Force -ErrorAction Ignore }
  }
}
& $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-0b.json')
& $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-0.json') (Join-Path $Out 'snap-0b.json') (Join-Path $Out 'diff-restored.json')

# ---- seal: read-only attribute, and deny writing, adding, deleting to Everyone, recursively ---------------
Step 'seal' {
  & attrib +R "$rt\*" /S /D
  & icacls $rt /deny '*S-1-1-0:(OI)(CI)(WD,AD,WEA,WA,DE,DC)' /T /C /Q
}
$probe = Join-Path $rt 'python\seal-probe.txt'
try { [IO.File]::WriteAllText($probe, 'x'); $status.seal_probe = 'WRITE SUCCEEDED: the folder is not sealed' }
catch { $status.seal_probe = "write refused: $($_.Exception.InnerException.Message)$($_.Exception.Message)" }
Write-Host "seal probe: $($status.seal_probe)"

Step 'suite-sealed' { & $HelperPy $m tee (Join-Path $Out 'suite-sealed.txt') $py $runTests }
$status.suite_logs['sealed'] = 'suite-sealed.txt'
& $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-2.json')
& $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-0.json') (Join-Path $Out 'snap-2.json') (Join-Path $Out 'diff-sealed.json')
& $HelperPy (Join-Path $tools 'manifest.py') snap $skills (Join-Path $Out 'snap-skills-1.json')
& $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-skills-0.json') (Join-Path $Out 'snap-skills-1.json') (Join-Path $Out 'diff-skills.json')

# ---- hooks and skill command lines under PowerShell 7 and Windows PowerShell 5.1, no sh ------
$savedPath = $env:PATH
$env:PATH = (($env:PATH -split $sep) | Where-Object {
  $_ -and -not (Get-ChildItem -LiteralPath $_ -Filter 'sh*' -File -ErrorAction Ignore | Where-Object { $_.BaseName -eq 'sh' })
}) -join $sep
$env:HOOK_TEST_REQUIRE = 'pwsh,powershell'
$env:SHELL_TEST_REQUIRE = 'pwsh,powershell'
$status.shells = "pwsh $($PSVersionTable.PSVersion) at $((Get-Command pwsh).Source); powershell $((& powershell -NoProfile -Command '$PSVersionTable.PSVersion.ToString()') -join '') at $((Get-Command powershell -ErrorAction Ignore).Source); sh on PATH: $([bool](Get-Command sh -ErrorAction Ignore))"
Write-Host $status.shells
Step 'hooks-powershell' { & $HelperPy $m tee (Join-Path $Out 'hooks.txt') $py (Join-Path $skills 'claude-code/hooks/tests/test_hook_launcher.py') }
Step 'skill-commands-powershell' { & $HelperPy $m tee (Join-Path $Out 'shell-commands.txt') $py (Join-Path $skills 'claude-code/skills/test_shell_neutral_commands.py') }
Remove-Item Env:HOOK_TEST_REQUIRE, Env:SHELL_TEST_REQUIRE
$env:PATH = $savedPath

# ---- PDF tools, uv, DLLs and signatures -----------------------------------------------------
$work = Join-Path $tmp "work-$Form-$Place"
if ($Extras) {
  Step 'pdf-samples' { & $py (Join-Path $tools 'samples.py') --repo $skills --work (Join-Path $work 'pdf') --out (Join-Path $Out 'pdf-windows.json') --bin (Join-Path $rt 'poppler\bin') }
  Step 'dll-check' { & $HelperPy (Join-Path $tools 'pedeps.py') check --folder $rt --system32 'C:\Windows\System32' --out (Join-Path $Out 'deps.json') }
  Step 'signatures' {
    $rows = Get-ChildItem -LiteralPath $rt -Recurse -File | Where-Object { $_.Extension -in '.exe', '.dll', '.pyd' } | ForEach-Object {
      $s = Get-AuthenticodeSignature -LiteralPath $_.FullName
      [ordered]@{ file = $_.FullName.Substring($rt.Length + 1); status = "$($s.Status)"; signer = "$($s.SignerCertificate.Subject)" }
    }
    $rows | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $Out 'signatures.json') -Encoding utf8
    $rows | Group-Object { $_.status } | ForEach-Object { Write-Host "$($_.Name): $($_.Count)" }
    $rows | Where-Object { $_.status -eq 'Valid' } | ForEach-Object { Write-Host "  signed: $($_.file) by $($_.signer)" }
  }
}
$pdfDir = Join-Path $work 'pdf'
if (-not (Test-Path -LiteralPath (Join-Path $pdfDir 'crop.pdf'))) {
  $pdfDir = Join-Path $work 'pdf-for-uv'
  & $py (Join-Path $tools 'samples.py') --repo $skills --work $pdfDir --out (Join-Path $Out 'pdf-windows-uvonly.json') --bin (Join-Path $rt 'poppler\bin') | Out-Null
}
Step 'uv' { & $py (Join-Path $tools 'uvcheck.py') --uv (Join-Path $rt 'uv') --python $py --repo $skills --pdf (Join-Path $pdfDir 'crop.pdf') --work (Join-Path $work 'uv') --out (Join-Path $Out 'uv.json') }
& $HelperPy (Join-Path $tools 'manifest.py') snap $rt (Join-Path $Out 'snap-3.json')
& $HelperPy (Join-Path $tools 'manifest.py') diff (Join-Path $Out 'snap-0.json') (Join-Path $Out 'snap-3.json') (Join-Path $Out 'diff-after-uv.json')

if ($Place -like 'long*') { Set-ItemProperty $lpKey -Name LongPathsEnabled -Value $lpBefore -Type DWord }
$status | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $Out 'status.json') -Encoding utf8
Remove-Item (Join-Path $Out 'snap-*.json') -ErrorAction Ignore
$failed = @($status.steps.Keys | Where-Object { $status.steps[$_].exit -ne 0 })
Write-Host "steps with a non-zero exit: $($failed -join ', ')"
if ($failed) { exit 1 } else { exit 0 }
