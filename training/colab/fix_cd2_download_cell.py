from pathlib import Path
import nbformat as nbf

path = Path('datasets/agents/code-review/notebooks/CD2.ipynb')
nb = nbf.read(path, as_version=4)
for cell in nb.cells:
    source = ''.join(cell.get('source', []))
    if 'def download_resumable' in source:
        prefix = """# Direct Zenodo download configuration\nfrom pathlib import Path\nimport shutil\n\nWORK = Path('/content/code-review')\nARCHIVES = WORK / 'archives'\nOUTPUT = WORK / 'cleaned'\nARCHIVES.mkdir(parents=True, exist_ok=True)\nOUTPUT.mkdir(parents=True, exist_ok=True)\nprint('Free disk GiB:', round(shutil.disk_usage('/content').free / 1024**3, 2))\n\n"""
        cell['source'] = prefix + source
        break
else:
    raise RuntimeError('Direct download cell not found')
nbf.write(nb, path)
print(path)
