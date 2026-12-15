import argparse, json, pathlib

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--spec", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--results", required=False)
    args = p.parse_args()
    m = json.loads((pathlib.Path(args.work_dir) / "metrics.json").read_text(encoding="utf-8"))
    assert m["checksum"] == 499500.0, f"bad checksum: {m['checksum']}"
    assert all(m["versions"].values()), "missing package version"
    print("SMOKE ASSERTIONS OK")

if __name__ == "__main__":
    main()