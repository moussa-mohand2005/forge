from app.quality_metrics import analyze_sources


def test_typescript_complexity_nested_blocks_and_standards():
    source = 'export function outer(x: any) {\n  function inner(y: number) { if (y == 0) { return 1; } return 0; }\n  return inner(x);\n}\n'
    report = analyze_sources({'sample.ts': source})
    item = report['files'][0]
    assert item['status'] == 'measured'
    assert {block['name']: block['complexity'] for block in item['complexity']} == {'outer': 1, 'inner': 2}
    assert {f['code'] for f in item['standards']} >= {'explicit-any', 'loose-equality'}
    assert 0 <= item['maintainability_index'] <= 100
    assert report['technical_debt_proxy']['measurement_incomplete'] is False


def test_javascript_syntax_errors_are_not_successful_metrics():
    item = analyze_sources({'bad.js': 'function bad( {'})['files'][0]
    assert item['status'] == 'syntax_error'
    assert item['complexity'] is None
    assert item['maintainability_index'] is None


def test_template_interpolation_does_not_turn_comments_and_blanks_into_sloc():
    source = 'const value = 1;\nexport const label = `value: ${value}`;\n\n// comment\n// another comment\n'
    item = analyze_sources({'template.ts': source})['files'][0]
    assert item['sloc'] == 2
