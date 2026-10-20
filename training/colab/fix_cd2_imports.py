from pathlib import Path
import nbformat as nbf

path = Path('datasets/agents/code-review/notebooks/CD2.ipynb')
nb = nbf.read(path, as_version=4)
for cell in nb.cells:
    source = ''.join(cell.get('source', []))
    if 'def download_resumable' in source:
        source = source.replace("from pathlib import Path\nimport shutil", "from pathlib import Path\nimport json, zipfile, hashlib, re, shutil")
        cell['source'] = source
        break
else:
    raise RuntimeError('Direct download cell not found')
nbf.write(nb, path)
print(path)
