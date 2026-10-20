from pathlib import Path
import nbformat as nbf

path = Path('datasets/agents/code-review/notebooks/CodeReview-cleaning-colab.ipynb')
nb = nbf.read(path, as_version=4)
cell = nbf.v4.new_code_cell(r'''# Alternative: download directly from Zenodo instead of using Google Drive.
# Run this cell OR the Drive-copy cell below, not both.
import requests

URLS = {
    'Comment_Generation.zip': 'https://zenodo.org/records/6900648/files/Comment_Generation.zip?download=1',
    'Code_Refinement.zip': 'https://zenodo.org/records/6900648/files/Code_Refinement.zip?download=1',
    'Diff_Quality_Estimation.zip': 'https://zenodo.org/records/6900648/files/Diff_Quality_Estimation.zip?download=1',
}

def download_resumable(name, url):
    target = ARCHIVES / name
    current = target.stat().st_size if target.exists() else 0
    headers = {'Range': f'bytes={current}-'} if current else {}
    response = requests.get(url, headers=headers, stream=True, timeout=120)
    response.raise_for_status()
    append = current > 0 and response.status_code == 206
    if current and not append:
        current = 0
    mode = 'ab' if append else 'wb'
    with target.open(mode) as output:
        for chunk in response.iter_content(chunk_size=8 * 1024 * 1024):
            if chunk:
                output.write(chunk)
    print(name, 'downloaded bytes:', target.stat().st_size)

for name, url in URLS.items():
    download_resumable(name, url)
print('Direct download completed.')''')
nb.cells.insert(2, cell)
nbf.write(nb, path)
print(path)
