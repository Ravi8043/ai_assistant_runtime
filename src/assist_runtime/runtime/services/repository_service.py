import os
from pathlib import Path
from typing import Any
from assist_runtime.runtime.cache import RuntimeCache

class RepositoryService:
    """Handles low-level file traversal and data gathering for repositories."""

    @staticmethod
    def scan_repository(repo_path: str) -> str:
        """Scans the repository and returns a cache reference ID to the raw data."""
        root_path = Path(repo_path).expanduser().resolve()
        if not root_path.is_dir():
            raise ValueError(f"Repository path is not a directory: {root_path}")
        ignore_dirs = {".git", ".venv", "__pycache__", "node_modules", "env", "venv", "env003", ".runtime", "chroma_db"}
        secret_names = {".env", ".envrc", ".npmrc", ".pypirc", "credentials", "credentials.json", "id_rsa", "id_ed25519"}
        file_list = []
        
        for root, dirs, files in os.walk(root_path, followlinks=False):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for f in files:
                lower_name = f.lower()
                if lower_name in secret_names or lower_name.startswith(".env.") or Path(f).suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
                    continue
                full_path = os.path.join(root, f)
                try:
                    Path(full_path).resolve(strict=True).relative_to(root_path)
                except (OSError, ValueError):
                    continue
                rel_path = os.path.relpath(full_path, root_path)
                try:
                    size = os.path.getsize(full_path)
                except OSError:
                    size = 0
                file_list.append({
                    "path": rel_path,
                    "absolute_path": full_path,
                    "size": size,
                    "ext": os.path.splitext(f)[1]
                })
                
        # Structure the payload
        payload = {
            "total_files": len(file_list),
            "files": file_list
        }
        
        return RuntimeCache.save_json(payload, prefix="repo_scan")
