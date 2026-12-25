"""Install fixed BGE weights, verify a local database or measure embedding batches."""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.rag_embeddings import DEFAULT_DIR, DIMENSIONS, FILES, MODEL_ID, REVISION, LocalEncoder, verify  # noqa: E402

MIB = 1024**2


def download(directory):
    for name, checksum in FILES.items():
        path = directory / name
        if path.exists():
            verify(path, checksum)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            part = Path(tmp) / "weight"
            url = f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}"
            with urlopen(url, timeout=90) as src, part.open("wb") as dest:
                while block := src.read(MIB):
                    dest.write(block)
            verify(part, checksum)
            part.replace(path)


def check(directory, enable):
    import numpy as np
    import psycopg
    from dotenv import dotenv_values
    from pgvector.psycopg import register_vector

    encoder = LocalEncoder(directory)
    docs = ["Return the sum of two numbers.", "Open a repository and read its Git history.",
            "Render the current weather."]
    vectors = encoder.encode(docs)
    query = encoder.encode(["How can I inspect commits?"], query=True)[0]
    scores = vectors @ query
    if not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5) or scores.argmax() != 1:
        raise ValueError("Unexpected embedding result")
    url = os.getenv("FORGE_DATABASE_URL") or dotenv_values(ROOT / "backend/.env")["FORGE_DATABASE_URL"]
    with psycopg.connect(url, connect_timeout=5) as db:
        if enable:
            db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(db)
        version = db.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()[0]
        db.execute("CREATE TEMP TABLE forge_vector_probe (id int, embedding vector(384)) ON COMMIT DROP")
        for i, vector in enumerate(vectors):
            db.execute("INSERT INTO forge_vector_probe VALUES (%s, %s)", (i, vector))
        nearest = db.execute("SELECT id FROM forge_vector_probe ORDER BY embedding <=> %s LIMIT 1",
                             (query,)).fetchone()[0]
        if nearest != 1:
            raise ValueError("Unexpected database ranking")
        return dict(pgvector=version, postgres=db.info.server_version, dimensions=DIMENSIONS,
                    cosine=scores.tolist(), top_document=docs[nearest], model=MODEL_ID,
                    revision=REVISION, sha256=FILES)


def benchmark(directory, size, length):
    proc = psutil.Process()
    baseline = proc.memory_info().rss
    start = time.perf_counter()
    encoder = LocalEncoder(directory)
    load = time.perf_counter() - start
    loaded = proc.memory_info().rss
    texts = [("def add_" + str(i) + "(x, y): return x + y\n") * 60 for i in range(16)]
    encoder.tokenizer.enable_truncation(max_length=length)
    actual = len(encoder.tokenizer.encode(texts[0]).ids)
    samples = []
    done = threading.Event()

    def sample():
        while not done.is_set():
            samples.append((proc.memory_info().rss, psutil.virtual_memory().available))
            done.wait(0.02)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    elapsed = []
    try:
        encoder.encode(texts[:size], batch_size=size)
        for _ in range(3):
            start = time.perf_counter()
            encoder.encode(texts, batch_size=size)
            elapsed.append(time.perf_counter() - start)
    finally:
        done.set()
        thread.join()
    return dict(batch=size, tokens=actual, load_s=load, baseline_mib=baseline/MIB,
                loaded_mib=loaded/MIB, peak_mib=max(s[0] for s in samples)/MIB,
                min_free_mib=min(s[1] for s in samples)/MIB, seconds_per_16=elapsed,
                chunks_per_s=16/statistics.median(elapsed))


def services():
    with urlopen("http://127.0.0.1:8000/api/model/status", timeout=8) as response:
        model = json.load(response)
    if model["status"] != "connected" or not model["lora_adapters"]:
        raise RuntimeError("Start Forge with Qwen and LoRA first")
    docker = subprocess.check_output(["docker", "version", "--format", "{{.Server.Version}}"], text=True)
    return dict(provider=model["provider"], model=Path(model["models"][0]).name,
                adapter=model["lora_adapters"][0]["file"], docker=docker.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["download", "check", "enable", "benchmark", "trial"])
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--length", type=int, default=512)
    args = parser.parse_args()
    if args.action == "download":
        download(args.directory)
    elif args.action == "trial":
        print(json.dumps(benchmark(args.directory, args.batch, args.length)))
    elif args.action == "benchmark":
        result = {"before": services(), "trials": []}
        for length in (128, 512):
            for batch in (1, 4, 8, 16):
                cmd = [sys.executable, __file__, "trial", "--directory", str(args.directory),
                       "--batch", str(batch), "--length", str(length)]
                result["trials"].append(json.loads(subprocess.check_output(cmd, timeout=180)))
        result["after"] = services()
        print(json.dumps(result, indent=2))
    else:
        print(json.dumps(check(args.directory, args.action == "enable"), indent=2))
