from pathlib import Path
import nbformat as nbf

old = Path('datasets/agents/code-review/notebooks/CodeReview-cleaning-colab.ipynb')
new = old.with_name('CD2.ipynb')
nb = nbf.read(old, as_version=4)
nb.metadata.setdefault('colab', {})['name'] = 'CD2.ipynb'
nbf.write(nb, new)
old.unlink()
print(new)
