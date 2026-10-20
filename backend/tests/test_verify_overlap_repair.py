import json

import pytest

from test_repair_training_overlap import fixture


def test_independent_full_accounting_preserves_test_and_checks_every_retained_row(tmp_path):
    from training.repair_training_overlap import derive_bundle
    from training.verify_overlap_repair import verify_repair
    source,audit,out,_=fixture(tmp_path)
    derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    result=verify_repair(source,out,audit,audit_lock=source.parent/'trusted-audit.json')
    assert result['verified'] is True
    assert result['datasets']['documentation']['source']==6
    assert result['datasets']['documentation']['retained']==2
    assert result['datasets']['documentation']['excluded']==4
    assert result['all_test_rows_unchanged'] is True
    assert result['known_audited_pairs_remaining']==0
    assert result['training_approved'] is False


def test_quarantine_content_must_match_its_bound_source_hash(tmp_path):
    from training.repair_training_overlap import derive_bundle
    from training.verify_overlap_repair import verify_repair
    source,audit,out,_=fixture(tmp_path)
    derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    entries=[json.loads(s) for s in (out/'quarantine.jsonl').read_text().splitlines()]
    entries[0]['record']['messages'][2]['content']='altered target'
    (out/'quarantine.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in entries))
    with pytest.raises(AssertionError):verify_repair(source,out,audit,audit_lock=source.parent/'trusted-audit.json')
    assert not (out/'independent-verification.json').exists()


def test_verifier_rejects_extra_output_rows_even_with_updated_archive_hash(tmp_path):
    import hashlib
    import zipfile
    from training.repair_training_overlap import derive_bundle
    from training.verify_overlap_repair import verify_repair
    source,audit,out,_=fixture(tmp_path)
    derive_bundle(source,audit,out,audit_lock=source.parent/'trusted-audit.json')
    path=out/'documentation-training-ready.zip'
    with zipfile.ZipFile(path) as z:contents={n:z.read(n) for n in z.namelist()}
    row=json.loads(contents['train.jsonl']);row['record_id']='invented'
    contents['train.jsonl']+=json.dumps(row).encode()+b'\n'
    with zipfile.ZipFile(path,'w') as z:
        for name,value in contents.items():z.writestr(name,value)
    manifest=json.loads((out/'manifest.json').read_text())
    manifest['build_stats']['documentation']['sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (out/'manifest.json').write_text(json.dumps(manifest))
    report=json.loads((out/'overlap-repair-report.json').read_text())
    report['manifest_sha256']=hashlib.sha256((out/'manifest.json').read_bytes()).hexdigest()
    (out/'overlap-repair-report.json').write_text(json.dumps(report))
    with pytest.raises(AssertionError):verify_repair(source,out,audit,audit_lock=source.parent/'trusted-audit.json')
    assert not (out/'independent-verification.json').exists()
