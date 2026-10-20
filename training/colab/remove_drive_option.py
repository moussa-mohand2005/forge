from pathlib import Path
import nbformat as nbf

path = Path('datasets/agents/code-review/notebooks/CodeReview-cleaning-colab.ipynb')
nb = nbf.read(path, as_version=4)
kept = []
removed = 0
for cell in nb.cells:
    source = ''.join(cell.get('source', []))
    if 'drive.mount' in source or 'DRIVE_SOURCE' in source:
        removed += 1
        continue
    kept.append(cell)
nb.cells = kept
nbf.write(nb, path)
print('Removed Drive cells:', removed)
print(path)
