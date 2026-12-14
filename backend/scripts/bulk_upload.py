"""Bulk upload 50-100+ documents from a local folder into RoMi."""
import argparse
import time
from pathlib import Path
import httpx

SUPPORTED = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".md"}


def main():
    parser = argparse.ArgumentParser(description="Bulk upload documents to RoMi")
    parser.add_argument("folder", help="Path to folder containing PDFs/docs")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Backend base URL")
    parser.add_argument("--username", default="operator1")
    parser.add_argument("--password", default="Password123!")
    parser.add_argument("--department", default="Manufacturing")
    args = parser.parse_args()

    folder = Path(args.folder)
    if not folder.is_dir():
        raise SystemExit(f"Folder not found: {folder}")

    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED)
    if not files:
        raise SystemExit(f"No supported files found in {folder}")

    print(f"Found {len(files)} files in {folder}")
    with httpx.Client(base_url=args.url, timeout=120.0) as client:
        login = client.post("/api/auth/login", json={"username": args.username, "password": args.password})
        if login.status_code != 200:
            raise SystemExit(f"Login failed ({login.status_code}): {login.text}")
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        ok, dup, fail = 0, 0, 0
        t0 = time.perf_counter()
        for idx, path in enumerate(files, start=1):
            with path.open("rb") as f:
                res = client.post(
                    "/api/documents/upload",
                    headers=headers,
                    data={"title": path.stem, "department": args.department, "version_label": "1.0"},
                    files={"file": (path.name, f, "application/octet-stream")},
                )
            if res.status_code == 200:
                ok += 1
                info = res.json()
                print(f"[{idx}/{len(files)}] OK  {path.name} ({info.get('page_count')}p, ocr={info.get('ocr_applied')})")
            elif res.status_code == 409:
                dup += 1
                print(f"[{idx}/{len(files)}] DUP {path.name}")
            else:
                fail += 1
                print(f"[{idx}/{len(files)}] ERR {path.name}: {res.status_code} {res.text[:120]}")

        elapsed = time.perf_counter() - t0
        print(f"\nDone in {elapsed:.1f}s -> Uploaded: {ok}, Duplicates: {dup}, Failed: {fail}")


if __name__ == "__main__":
    main()
