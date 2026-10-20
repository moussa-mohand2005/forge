import unittest
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
from cleaning import clean_documentation, clean_repair, split_for_repo, has_sensitive_content, corpus


class CleaningTests(unittest.TestCase):
    def test_documentation_target_removed_from_input(self):
        row = clean_documentation('def add(a, b):\n    """Add two numeric values together."""\n    return a + b', 'Add two numeric values together.')
        self.assertNotIn('Add two numeric', row['messages'][1]['content'])
        self.assertEqual(row['messages'][2]['content'], 'Add two numeric values together.')

    def test_invalid_code_not_kept(self):
        self.assertIsNone(clean_documentation('def broken(', 'A sufficiently long description.'))

    def test_multiple_leading_docstrings_do_not_leak(self):
        row = clean_documentation('def f(x):\n    "first doc"\n    "second doc"\n    return x + 1', 'Return the input incremented by one.')
        self.assertNotIn('second doc', row['messages'][1]['content'])

    def test_sensitive_material_rejected(self):
        self.assertTrue(has_sensitive_content('-----BEGIN PRIVATE KEY-----'))
        self.assertTrue(has_sensitive_content('api_key = "abcdef0123456789abcdef0123456789"'))
        self.assertFalse(has_sensitive_content('def api_key(value): return value'))

    def test_repair_input_does_not_include_added_fix(self):
        patch = 'diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-return 0\n+return 12345\n'
        row = clean_repair('Return the correct answer instead of zero.', patch)
        self.assertNotIn('12345', row['messages'][1]['content'])
        self.assertEqual(row['messages'][2]['content'], patch.strip())

    def test_duplicate_code_not_leaked_across_repos(self):
        a = {'messages': [{'role':'user','content':'same code'}, {'role':'assistant','content':'one'}], 'provenance': {'repo':'a/a'}}
        b = {'messages': [{'role':'user','content':'same   code'}, {'role':'assistant','content':'two'}], 'provenance': {'repo':'b/b'}}
        accepted, rejected = corpus([a, b])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(rejected, 1)

    def test_repo_partition_is_case_insensitive(self):
        self.assertEqual(split_for_repo('Pandas-Dev/Pandas'), split_for_repo('pandas-dev/pandas'))

    def test_license_bytes_preserved_with_crlf(self):
        import build_real_corpus as builder
        raw = b'Permission is hereby granted, free of charge\r\nTHE SOFTWARE IS PROVIDED "AS IS"\r\n'
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return raw
        with tempfile.TemporaryDirectory() as directory, patch.object(builder, 'ROOT', Path(directory)), patch.object(builder.urllib.request, 'urlopen', return_value=Response()):
            _, evidence = builder.license_for(('example/repo', 'a'*40))
            stored = (Path(directory)/evidence['evidence_file']).read_bytes()
            self.assertEqual(stored, raw)
            self.assertEqual(hashlib.sha256(stored).hexdigest(), evidence['sha256'])

if __name__ == '__main__': unittest.main()
