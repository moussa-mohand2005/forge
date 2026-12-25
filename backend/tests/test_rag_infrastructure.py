import numpy as np
import pytest
import tree_sitter as ts
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
import networkx as nx
from rank_bm25 import BM25Okapi

from app.rag_embeddings import DEFAULT_DIR, DIMENSIONS, FILES, LocalEncoder


def test_repository_dependencies():
    for grammar, source in [
        (tree_sitter_python.language, b"def add(x): return x+1"),
        (tree_sitter_javascript.language, b"const add = x => x+1"),
        (tree_sitter_typescript.language_typescript, b"const x: number = 1"),
        (tree_sitter_typescript.language_tsx, b"const x = <span />"),
    ]:
        parser = ts.Parser(ts.Language(grammar()))
        assert not parser.parse(source).root_node.has_error
    assert nx.has_path(nx.DiGraph([("caller", "callee")]), "caller", "callee")
    assert BM25Okapi([["add"], ["remove"], ["list"]]).get_scores(["remove"]).argmax() == 1


def test_rejects_invalid_weights_before_loading(tmp_path):
    path = tmp_path / "onnx/model_int8.onnx"
    path.parent.mkdir()
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="digest"):
        LocalEncoder(tmp_path)


def test_batching_and_pooling_without_files():
    from types import SimpleNamespace

    encoder = LocalEncoder.__new__(LocalEncoder)
    batches = []
    sizes = []

    def tokenize(batch):
        batches.append(batch)
        lengths = [129 if t == "long" else 2 for t in batch]
        return [SimpleNamespace(ids=[1]*n, attention_mask=[1]*n, type_ids=[0]*n) for n in lengths]

    def run(outputs, inputs):
        assert outputs == ["last_hidden_state"]
        sizes.append(len(inputs["input_ids"]))
        values = np.zeros((*inputs["input_ids"].shape, DIMENSIONS), dtype=np.float32)
        values[:, 0, 1] = 3
        values[:, 1, 2] = 4
        return [values]

    encoder.tokenizer = SimpleNamespace(encode_batch=tokenize)
    encoder.session = SimpleNamespace(run=run)
    v = encoder.encode(["a", "b", "c"], batch_size=2, query=True)
    assert [len(b) for b in batches] == [2, 1]
    assert batches[0][0].endswith("passages: a")
    assert v.shape == (3, 384)
    assert np.all(v[:, 1] == 1) and np.all(v[:, 2] == 0)
    assert encoder.encode([]).shape == (0, 384)
    sizes.clear()
    encoder.encode(["short"] * 8 + ["long", "short"])
    assert sizes == [4, 4, 1, 1]
    for invalid in (0, 17):
        with pytest.raises(ValueError):
            encoder.encode(["item"], batch_size=invalid)


@pytest.mark.skipif(not all((DEFAULT_DIR / f).exists() for f in FILES), reason="Local BGE weights absent")
def test_local_encoder():
    encoder = LocalEncoder()
    matrix = encoder.encode(["The git commit history", "A recipe for pancakes"])
    query = encoder.encode(["repository commits"], query=True)
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1)
    assert int((query @ matrix.T).argmax()) == 0
