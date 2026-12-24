# Build a codebase dump for one kind of task.  Usage: tools\dump.ps1 [core|quarter|extractor|full]
param([ValidateSet('core', 'quarter', 'extractor', 'full')][string]$Set = 'core')

$docs = 'README.md', 'docs'
$core = 'pmsgains', 'tests', 'pyproject.toml'
$sets = @{
    core      = $docs + $core
    quarter   = $docs + $core + 'tools/run_quarter.py', 'tools/run_q2.py', 'tools/compare_q2_gains.py',
                'tools/security_register.py', 'legacy/pms_rules_probe_v2.py'
    extractor = $docs + 'backend/bridge.py', 'backend/extractor.py', 'src', 'main.js', 'preload.js',
                'package.json', 'tools/test_extractor_output.py'
    full      = $docs + $core + 'backend', 'legacy', 'src', 'tools', 'main.js', 'preload.js', 'package.json'
}

Set-Location (Split-Path $PSScriptRoot -Parent)
npx ai-digest -i $sets[$Set] -o "only_code_$Set.md"
