"""Deploy the MAVISE API + SPA to a Hugging Face Space (Docker).

Prerequisites:
    pip install huggingface_hub
    hf auth login        (or set the HF_TOKEN environment variable)

Usage:
    python deploy_hf.py <username>/<space-name>
    e.g. python deploy_hf.py myuser/mavise
"""
import os
import sys

from huggingface_hub import HfApi

def main():
    if len(sys.argv) != 2 or "/" not in sys.argv[1]:
        print(__doc__)
        sys.exit(1)
    space_id = sys.argv[1]

    root = os.path.dirname(os.path.abspath(__file__))
    api = HfApi()

    print(f"Creating (or reusing) Space: {space_id}")
    api.create_repo(repo_id=space_id, repo_type="space", space_sdk="docker", exist_ok=True)

    print("Uploading project files (this includes the 19 MB checkpoint on first run)...")
    api.upload_folder(
        folder_path=root,
        repo_id=space_id,
        repo_type="space",
        allow_patterns=[
            "Dockerfile",
            "requirements-server.txt",
            "api/*.py",
            "frontend/db.py",
            "frontend/static/*",
            "inference/*.py",
            "models/*.py",
            "data/*.py",
            "evaluation/*.py",
            "checkpoints/mavise_best.pth",
        ],
        ignore_patterns=["**/__pycache__/**", "*.pyc"],
        commit_message="Deploy MAVISE API",
    )

    # The Space README (with the required HF metadata header) is kept as
    # README_HF.md locally so it doesn't clash with the project README.
    api.upload_file(
        path_or_fileobj=os.path.join(root, "README_HF.md"),
        path_in_repo="README.md",
        repo_id=space_id,
        repo_type="space",
        commit_message="Update Space README",
    )

    print()
    print(f"Done. Space page:  https://huggingface.co/spaces/{space_id}")
    owner, name = space_id.split("/")
    print(f"App URL (once built): https://{owner}-{name}.hf.space".replace("_", "-"))
    print("First build takes ~10-15 minutes (installs torch and compiles pesq).")

if __name__ == "__main__":
    main()
