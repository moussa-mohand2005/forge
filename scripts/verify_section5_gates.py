"""Live negative checks for the section-5 patch approval protocol."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from evaluate_section5_quality import execute, OUT, save  # noqa: E402


def main():
    cases = json.loads((ROOT / 'evaluation/section5/cases.json').read_text(encoding='utf-8'))
    by_id = {case['id']: case for case in cases}
    early_case = dict(by_id['py-json-eval'], id='runner-early-exit')
    early = execute(early_case, 'negative', 'import os\n\ndef parse_json(text):\n    os._exit(0)\n', early_case['tests'])
    # Keep the original case id so execute applies the frozen symlink probe.
    path_case = by_id['py-path-escape']
    lexical_only = "from pathlib import Path\n\ndef read_note(root, name):\n    if Path(name).is_absolute() or '..' in Path(name).parts:\n        raise ValueError('rejected')\n    return (Path(root) / name).read_text(encoding='utf-8')\n"
    link = execute(path_case, 'lexical-only-negative', lexical_only, path_case['tests'])
    report = {'early_exit_rejected': early['passed'] is False,
              'early_exit_container_status': early['execution']['status'],
              'early_exit_test_summary': early['execution']['test_summary'],
              'symlink_only_fix_rejected': link['passed'] is False,
              'symlink_assertion_observed': 'stable symlink escaped root' in link['execution']['stdout']}
    report['passed'] = all(report[key] for key in ('early_exit_rejected', 'symlink_only_fix_rejected', 'symlink_assertion_observed'))
    save(OUT / 'approval-gates.json', report)
    print(json.dumps(report, indent=2))
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
