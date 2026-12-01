#!/usr/bin/env python3
"""Génère manifest.json (avec les SHA-256) pour le modpack Felix.

Usage :
  python tools/generate_manifest.py
      Scanne game/ (fichiers « sync »), defaults/ (fichiers « default ») et launcher/ (fichiers du launcher),
      puis écrit manifest.json.

  python tools/generate_manifest.py --import-from "C:\\Users\\moi\\Documents\\FelixLauncher\\felix-factory"
      Copie d'abord (en miroir) TOUS les dossiers de ton dossier de jeu local vers game/ (mods, config,
      kubejs, tacz... un nouveau dossier est repris automatiquement), sauf ceux de la liste d'exclusion
      (saves, logs, versions...), puis génère manifest.json.
      pack.json : "include" (["*"] = tout, ou une liste précise), "exclude" (dossiers en plus à ne pas envoyer)
      et "includeFiles" (fichiers isolés à la racine du jeu).

Options :
  --base-url URL   Adresse de base des fichiers (par défaut : raw.githubusercontent.com du dépôt)

Aucune dépendance : Python 3.8+ suffit.
"""

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "pack.json"
GAME = ROOT / "game"
DEFAULTS = ROOT / "defaults"
LAUNCHER = ROOT / "launcher"
MANIFEST = ROOT / "manifest.json"

IGNORED_NAMES = {"LISEZMOI.txt", "README.md", ".gitkeep", ".DS_Store", "Thumbs.db", "desktop.ini"}
IGNORED_SUFFIXES = (".part", ".tmp")
DEFAULT_INCLUDE = ["*"]  # "*" = tous les dossiers du jeu local, sauf ceux de la liste d'exclusion
# Dossiers qui ne doivent jamais partir chez les joueurs (mondes, journaux, fichiers d'installation...)
DEFAULT_EXCLUDE = {
    "saves", "logs", "crash-reports", "screenshots", "versions", "libraries", "assets", "runtime",
    "backups", "cache", "debug", "downloads", "natives", "webcache", "local", "mods-disabled",
    ".felix", ".git", ".fabric", ".mixin.out",
}
GITHUB_LIMIT = 100 * 1024 * 1024  # GitHub refuse les fichiers de plus de 100 Mo


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_ignored(path: Path) -> bool:
    return path.name in IGNORED_NAMES or path.name.endswith(IGNORED_SUFFIXES)


def same_content(a: Path, b: Path) -> bool:
    return a.stat().st_size == b.stat().st_size and sha256_file(a) == sha256_file(b)


def mirror(src: Path, dst: Path):
    """Copie src vers dst en miroir. Retourne (copiés, supprimés)."""
    dst.mkdir(parents=True, exist_ok=True)
    wanted = set()
    copied = 0
    for f in sorted(src.rglob("*")):
        if not f.is_file() or is_ignored(f):
            continue
        rel = f.relative_to(src)
        wanted.add(rel)
        target = dst / rel
        if not target.exists() or not same_content(f, target):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            copied += 1
    removed = 0
    for f in sorted(dst.rglob("*")):
        if f.is_file() and not is_ignored(f) and f.relative_to(dst) not in wanted:
            f.unlink()
            removed += 1
    return copied, removed


def purge(folder: Path) -> int:
    """Supprime les fichiers d'un dossier de game/ (sauf les LISEZMOI)."""
    removed = 0
    for f in sorted(folder.rglob("*")):
        if f.is_file() and not is_ignored(f):
            f.unlink()
            removed += 1
    return removed


def import_from(local: Path, pack: dict) -> None:
    if not local.is_dir():
        sys.exit(f"Dossier introuvable : {local}")
    print(f"Import depuis {local} :")

    include = pack.get("include", DEFAULT_INCLUDE)
    exclude = DEFAULT_EXCLUDE | set(pack.get("exclude", []))
    local_dirs = sorted(d.name for d in local.iterdir() if d.is_dir())

    if "*" in include:
        # Tous les dossiers du jeu local (un nouveau dossier, comme celui d'un add-on, est repris tout seul).
        explicit = [name for name in include if name != "*"]
        folders = [d for d in local_dirs if d not in exclude or d in explicit]
        ignored = [d for d in local_dirs if d not in folders]
        auto = True
    else:
        folders = [d for d in include if (local / d).is_dir()]
        for name in include:
            if not (local / name).is_dir():
                print(f"  {name}: absent (ignoré)")
        ignored = []
        auto = False

    if not folders:
        sys.exit("Aucun dossier à importer : est-ce bien ton dossier de jeu (avec mods, config...) ?")

    for folder in folders:
        copied, removed = mirror(local / folder, GAME / folder)
        print(f"  {folder}: {copied} fichier(s) copié(s), {removed} supprimé(s)")
    if ignored:
        print("  ignorés (exclus) : " + ", ".join(ignored))

    if auto and GAME.is_dir():
        # Un dossier supprimé de ton jeu local disparaît aussi de game/ (miroir complet).
        for d in sorted(p for p in GAME.iterdir() if p.is_dir()):
            if d.name not in folders and d.name not in exclude:
                removed = purge(d)
                if removed:
                    print(f"  {d.name}: absent du jeu local, {removed} fichier(s) retiré(s) de game/")

    # Fichiers isolés à la racine du dossier du jeu (ex. un fichier de config qui n'est pas dans config/)
    for name in pack.get("includeFiles", []):
        src = local / name
        if not src.is_file():
            print(f"  {name}: absent (ignoré)")
            continue
        target = GAME / name
        if target.exists() and same_content(src, target):
            print(f"  {name}: déjà à jour")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            print(f"  {name}: copié")


def scan(base: Path, folder: str, mode: str, base_url: str) -> list:
    entries = []
    if not base.is_dir():
        return entries
    for f in sorted(base.rglob("*")):
        if not f.is_file() or is_ignored(f):
            continue
        rel = f.relative_to(base).as_posix()
        size = f.stat().st_size
        if size > GITHUB_LIMIT:
            print(f"ATTENTION : {rel} dépasse 100 Mo, GitHub refusera ce fichier. "
                  f"Utilise plutôt une adresse externe (champ \"external\" de pack.json).")
        entries.append({
            "path": rel,
            "url": f"{base_url}/{folder}/{quote(rel)}",
            "sha256": sha256_file(f),
            "size": size,
            "mode": mode,
        })
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Génère manifest.json pour le modpack Felix.")
    parser.add_argument("--import-from", metavar="DOSSIER", help="Dossier de jeu local à copier dans game/")
    parser.add_argument("--base-url", help="Adresse de base des fichiers")
    args = parser.parse_args()

    pack = json.loads(PACK.read_text(encoding="utf-8"))

    if args.import_from:
        import_from(Path(args.import_from), pack)

    repo = os.environ.get("GITHUB_REPOSITORY") or pack.get("repository", "Felix-Mcorg/felix-modpack")
    branch = os.environ.get("GITHUB_REF_NAME") or pack.get("branch", "main")
    base_url = (args.base_url or f"https://raw.githubusercontent.com/{repo}/{branch}").rstrip("/")

    files = scan(GAME, "game", "sync", base_url) + scan(DEFAULTS, "defaults", "default", base_url)
    launcher_assets = scan(LAUNCHER, "launcher", "sync", base_url)  # fichiers du launcher (logo, fond, thème...)

    for ext in pack.get("external", []):  # fichiers hébergés ailleurs (ex. Modrinth)
        files.append({
            "path": ext["path"],
            "url": ext["url"],
            "sha256": ext["sha256"].lower(),
            "size": int(ext.get("size", 0)),
            "mode": ext.get("mode", "sync"),
        })

    paths = [f["path"].lower() for f in files]
    duplicates = sorted({p for p in paths if paths.count(p) > 1})
    if duplicates:
        sys.exit("Fichiers en double dans le manifest : " + ", ".join(duplicates))
    files.sort(key=lambda f: f["path"].lower())

    manifest = {
        "schema": 1,
        "name": pack["name"],
        "version": "",
        "minecraft": pack["minecraft"],
        "server": pack.get("server"),
        "files": files,
        "launcherAssets": launcher_assets,
    }

    # La version ne change que si le contenu change (évite des commits inutiles).
    body = {k: v for k, v in manifest.items() if k != "version"}
    previous = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else None
    if previous and {k: v for k, v in previous.items() if k != "version"} == body:
        manifest["version"] = previous["version"]
    else:
        manifest["version"] = datetime.now(timezone.utc).strftime("%Y.%m.%d.%H%M")

    MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    total = sum(f["size"] for f in files)
    print(f"manifest.json : {len(files)} fichier(s) de jeu, {len(launcher_assets)} fichier(s) du launcher, "
          f"{total / 1048576:.1f} Mo, version {manifest['version']}")


if __name__ == "__main__":
    main()
