import hashlib
import json
from pathlib import Path
import tempfile
import sqlite3
import zipfile
import unittest
from unittest.mock import patch

from training.pipelines.adapters import adapt
from training.pipelines.run import build, canonical_repo, partition
from training.pipelines.sources import read
from training.pipelines.verify import verify


class PipelineTests(unittest.TestCase):
    def row(self, group, text, target='answer', split='train'):
        return {'group': group, 'input': text, 'target': target, 'upstream_split': split}

    def test_holdout_repo_never_moves_to_training(self):
        rows = [self.row('repo', 'a', split='train'), self.row('repo', 'b', split='test')]
        result, _ = partition(rows)
        self.assertEqual({r['split'] for r in result}, {'test'})

    def test_cross_repo_duplicate_links_entire_groups(self):
        rows = [self.row('a', 'same'), self.row('a', 'different'), self.row('b', 'same', split='test')]
        result, rejects = partition(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual({r['split'] for r in result}, {'test'})
        self.assertEqual(rejects['exact_duplicate'], 1)

    def test_conflicting_targets_are_quarantined(self):
        result, counts = partition([self.row('a', 'same', 'yes'), self.row('b', 'same', 'no')])
        self.assertFalse(result)
        self.assertEqual(counts['conflicting_targets'], 2)

    def test_literals_not_collapsed_by_exact_dedup(self):
        result, _ = partition([self.row('a', 'return "a b"'), self.row('a', 'return "a  b"')])
        self.assertEqual(len(result), 2)

    def test_near_duplicate_heldout_group(self):
        text = ' '.join('identifier' + str(i) for i in range(200))
        result, _ = partition([self.row('a', text), self.row('b', text + ' suffix', split='test')])
        self.assertEqual({r['split'] for r in result}, {'test'})

    def test_repo_normalization(self):
        self.assertEqual(canonical_repo('https://github.com/Owner/Repo.git'), 'owner/repo')

    def test_review_without_provenance_rejected(self):
        with self.assertRaisesRegex(ValueError, 'missing_repository'):
            adapt('codereviewer-comment-generation', {'oldf':'code', 'patch':'diff', 'msg':'Check this null value'})

    def test_quality_not_fabricated_as_bug(self):
        row = adapt('codereviewer-quality', {'y':0, 'patch':'diff', 'proj':'p'})
        self.assertEqual(row['target'], '0')
        self.assertEqual(row['task'], 'review_quality_label')

    def test_dangerous_command_is_quarantined(self):
        with self.assertRaisesRegex(ValueError, 'safety_review'):
            adapt('nl2bash', {'instruction':'delete files', 'command':'rm -rf /tmp/test'})

    def test_python_target_removed(self):
        row = adapt('codesearchnet-python', {'repository_name':'p/r',
            'func_code_string':'def sum_values(a, b):\n    """Return the sum of the two supplied values."""\n    return a + b',
            'func_documentation_string':'Return the sum of the two supplied values.'})
        self.assertNotIn(row['target'], row['input'])

    def test_refinement_target_not_in_prompt(self):
        row = adapt('codereviewer-code-refinement', {'repo':'p/r','old':'return x','comment':'Handle null','new':'return x or 0'})
        self.assertNotIn(row['target'], row['input'])

    def test_methods_uses_focal_method(self):
        row = adapt('methods2test', {'repository':{'url':'https://github.com/p/r'},
            'focal_method':{'body':'int f() { return 1; }'},
            'test_case':{'body':'@Test public void testF() { assertEquals(1, f()); }'}})
        self.assertNotIn(row['target'], row['input'])
        self.assertEqual(row['task'], 'java_junit')

    def test_cve_keeps_description_in_target(self):
        row = adapt('cvefixes', {'repo_url':'https://github.com/p/r','code_before':'unsafe_call(x)',
            'description':'An unchecked input allows an overflow.', 'cve_id':'CVE-2000-0001'})
        self.assertNotIn(row['target'], row['input'])

    def test_cve_normalizes_english_description_and_strips_license_header(self):
        row = adapt('cvefixes', {'repo_url':'https://github.com/p/r',
            'code_before':'/* Copyright 2020 Example */\n/* Licensed under the Apache License */\npackage p;\nclass A {}',
            'description':"[{'lang': 'en', 'value': 'An unchecked input allows an overflow.'}]",
            'cve_id':'CVE-2000-0001', 'old_path':'src/main/java/p/A.java', 'hash':'abc',
            'programming_language':'Java'})
        self.assertEqual(row['target'], 'An unchecked input allows an overflow.')
        self.assertNotIn('Copyright', row['input'])
        self.assertIn('package p;', row['input'])
        self.assertEqual(row['metadata']['language'], 'Java')

    def test_cve_excludes_test_files(self):
        with self.assertRaisesRegex(ValueError, 'test_file_excluded'):
            adapt('cvefixes', {'repo_url':'https://github.com/p/r', 'code_before':'class A {}',
                'description':'Recorded vulnerability', 'old_path':'src/test/java/p/ATest.java'})

    def test_cve_normalizes_markdown_repository_url(self):
        row = adapt('cvefixes', {'repo_url':'[https://bitbucket.org/p/r](https://bitbucket.org/p/r)',
            'code_before':'package p; class A {}', 'description':'Recorded vulnerability',
            'old_path':'src/main/java/p/A.java'})
        self.assertEqual(row['repo'], 'https://bitbucket.org/p/r')

    def test_cve_zip_not_executed(self):
        with self.assertRaisesRegex(ValueError, 'SQLite'):
            list(read('cvefixes', 'data.zip'))

    def test_javascript_removes_comments_preserves_strings(self):
        row = adapt('codesearchnet-javascript', {'repository_name':'p/r',
            'func_code_string':'/** Return a URL for this service. */ function url() { return "https://a/b"; }',
            'func_documentation_string':'Return a URL for this service.'})
        self.assertNotIn(row['target'], row['input'])
        self.assertIn('https://a/b', row['input'])

    def test_invalid_javascript_rejected(self):
        with self.assertRaisesRegex(ValueError,'javascript_syntax'):
            adapt('codesearchnet-javascript', {'repository_name':'p/r',
                'func_code_string':'function ( {', 'func_documentation_string':'Broken function.'})

    def test_zip_stream_does_not_extract_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'source.zip'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('../msg-test.jsonl','{"id":1}\ninvalid\n')
            rows=list(read('codereviewer-comment-generation',path))
            self.assertEqual(rows[0],({'id':1},'test'))
            self.assertEqual(rows[1][0]['_error'],'invalid_json_record')
            self.assertEqual(len(list(Path(tmp).iterdir())),1)

    def test_sqlite_cve_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'data.db'
            db=sqlite3.connect(path)
            db.executescript('''CREATE TABLE file_change(file_change_id,code_before,programming_language,old_path,hash);
                CREATE TABLE method_change(method_change_id,file_change_id,name,signature,before_change,code,start_line,end_line,token_count);
                CREATE TABLE fixes(repo_url,hash,cve_id);
                CREATE TABLE cve(cve_id,description);
                INSERT INTO file_change VALUES(1,'old code','C','file.c','abc');
                INSERT INTO method_change VALUES('method-1',1,'target','int target()', 'True','old method code','1','3','8');
                INSERT INTO fixes VALUES('https://github.com/p/r','abc','CVE-1');
                INSERT INTO cve VALUES('CVE-1','Recorded vulnerability');''')
            db.close()
            rows=list(read('cvefixes',path))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0]['description'],'Recorded vulnerability')
            self.assertEqual(rows[0][0]['code_before'],'old method code')
            self.assertEqual(rows[0][0]['method_name'],'target')

    def test_sqlite_cve_reads_before_methods_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'data.db'
            db=sqlite3.connect(path)
            db.executescript('''CREATE TABLE file_change(file_change_id,code_before,programming_language,old_path,hash);
                CREATE TABLE method_change(method_change_id,file_change_id,name,signature,before_change,code,start_line,end_line,token_count);
                CREATE TABLE fixes(repo_url,hash,cve_id);
                CREATE TABLE cve(cve_id,description);
                INSERT INTO file_change VALUES(1,'old file','Python','file.py','abc');
                INSERT INTO method_change VALUES('before',1,'before_method','def before()', 'True','before code','1','2','4');
                INSERT INTO method_change VALUES('after',1,'after_method','def after()', 'False','after code','1','2','4');
                INSERT INTO fixes VALUES('https://github.com/p/r','abc','CVE-1');
                INSERT INTO cve VALUES('CVE-1','Recorded vulnerability');''')
            db.close()
            rows=list(read('cvefixes',path))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0]['method_name'], 'before_method')

    def test_nl_alignment_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'data/bash'
            directory.mkdir(parents=True)
            (directory/'all.nl').write_text('one\ntwo\n')
            (directory/'all.cm').write_text('pwd\n')
            with self.assertRaisesRegex(ValueError, 'different row counts'): list(read('nl2bash', tmp))

    def fixture(self, root, approved=True):
        (root/'raw').write_text('placeholder')
        (root/'LICENSE').write_text('fixture license evidence')
        evidence = {'nl2bash:0': {'approved_for_training': approved, 'scope':'fixture-only',
            'spdx':'MIT', 'repo':'TellinaTool/nl2bash', 'evidence_file':'LICENSE',
            'sha256':hashlib.sha256((root/'LICENSE').read_bytes()).hexdigest()}}
        (root/'licenses.json').write_text(json.dumps(evidence))
        return {'project_root':str(root), 'license_approvals':'licenses.json',
            'sources':[{'source':'nl2bash','path':'raw'}], 'max_tokens':100}

    def test_export_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cfg=self.fixture(root)
            with patch('training.pipelines.run.read', return_value=iter([({'instruction':'show working directory','command':'pwd'},None)])):
                report=build(cfg, root/'out', lambda _: 20)
            self.assertEqual(sum(v for k,v in report['counts'].items() if k.startswith('accepted:')),1)
            rows=list((root/'out').glob('devops/*.jsonl'))
            self.assertEqual(len(rows),1)
            record=json.loads(rows[0].read_text())
            self.assertEqual(record['messages'][-1]['content'],'pwd')
            self.assertEqual(verify(root/'out')['rows'],1)
            record['input_hash']='tampered'
            rows[0].write_text(json.dumps(record)+'\n')
            with self.assertRaisesRegex(ValueError,'hash mismatch'): verify(root/'out')
            with self.assertRaisesRegex(ValueError,'new directory'): build(cfg, root/'out', lambda _: 20)

    def test_unapproved_and_overlong_never_exported(self):
        for approved, tokens, reason in [(False,20,'unverified_license'),(True,101,'token_budget_exceeded')]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp); cfg=self.fixture(root,approved)
                with patch('training.pipelines.run.read', return_value=iter([({'instruction':'working directory','command':'pwd'},None)])):
                    report=build(cfg,root/'out',lambda _:tokens)
                self.assertEqual(report['counts']['nl2bash:rejected:'+reason],1)
                self.assertFalse(list((root/'out').glob('*/*.jsonl')))

    def test_evaluation_sources_not_trainable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); cfg=self.fixture(root)
            cfg['sources'][0]['source']='testgeneval'
            with self.assertRaisesRegex(ValueError,'training-ineligible'): build(cfg,root/'out',lambda _:20)

    def test_verify_accepts_prepared_real_data_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'prepared'
            root.mkdir()
            (root / 'manifest.json').write_text(json.dumps({'accepted_count': 1, 'splits': {'train': 1, 'validation': 0, 'test': 0}}))
            (root / 'LICENSE').write_bytes(b'MIT')
            row = {
                'id': 'row-1', 'split': 'train', 'task': 'bug_fix',
                'messages': [
                    {'role': 'system', 'content': 'system'},
                    {'role': 'user', 'content': 'fix this'},
                    {'role': 'assistant', 'content': 'diff --git a/a b/a\n@@ -1 +1 @@'},
                ],
                'provenance': {'repo': 'https://example.invalid/repo', 'commit': 'a' * 40,
                    'license': {'commit': 'a' * 40, 'spdx_candidate': 'MIT', 'evidence_file': 'LICENSE',
                                'sha256': hashlib.sha256(b'MIT').hexdigest()}},
            }
            (root / 'train.jsonl').write_text(json.dumps(row) + '\n')
            (root / 'validation.jsonl').write_text('')
            (root / 'test.jsonl').write_text('')
            with zipfile.ZipFile(root / 'forge-real-data-pilot.zip', 'w') as archive:
                archive.write(root / 'train.jsonl', 'train.jsonl')
                archive.writestr('validation.jsonl', '')
                archive.writestr('test.jsonl', '')

            result = verify(root)

            self.assertEqual(result['rows'], 1)
            self.assertEqual(result['verification_mode'], 'prepared_bundle')


if __name__ == '__main__': unittest.main()
