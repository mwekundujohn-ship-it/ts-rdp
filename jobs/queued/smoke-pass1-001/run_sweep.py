import argparse, json, pathlib, platform, numpy, pandas, pyarrow, numba, scipy

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    spec = json.loads(pathlib.Path(args.spec).read_text(encoding="utf-8"))
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    arr = numpy.arange(1000, dtype=numpy.float64)
    metrics = {
        "experiment": spec["experiment"],
        "os": platform.platform(),
        "python": platform.python_version(),
        "versions": {
            "numpy": numpy.__version__,
            "pandas": pandas.__version__,
            "pyarrow": pyarrow.__version__,
            "numba": numba.__version__,
            "scipy": scipy.__version__,
        },
        "checksum": float(arr.sum()),
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print("SMOKE SWEEP OK:", metrics["checksum"])

if __name__ == "__main__":
    main()