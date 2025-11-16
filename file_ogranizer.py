import argparse
import shutil
from pathlib import Path
from datetime import datetime

# 🧭 Define categories
# Each category (like "Images") has a set of file extensions that belong there.
CATEGORIES = {
    "Documents": {".pdf", ".docx", ".txt", ".csv"},
    "Images": {".jpg", ".jpeg", ".png", ".gif"},
    "Videos": {".mp4", ".mov", ".avi"},
    "Audio": {".mp3", ".wav"},
    "Archives": {".zip", ".rar"},
    "Code": {".py", ".html", ".css", ".js"},
    "Other": set()  # anything that doesn’t fit above
}

def pick_category(ext: str) -> str:
    """Figure out which folder a file belongs in based on its extension."""
    ext = ext.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return "Other"

def unique_path(base: Path) -> Path:
    """Avoid overwriting: if file exists, add (1), (2), etc."""
    if not base.exists():
        return base
    counter = 1
    while True:
        new_name = f"{base.stem} ({counter}){base.suffix}"
        candidate = base.with_name(new_name)
        if not candidate.exists():
            return candidate
        counter += 1

def month_stamp(p: Path) -> str:
    """Return 'YYYY-MM' based on file’s last modified date."""
    ts = datetime.fromtimestamp(p.stat().st_mtime)
    return ts.strftime("%Y-%m")

def organize(root: Path, by_date: bool = True, dry_run: bool = True):
    """Main organizer function."""
    print("🔍 Scanning folder:", root)

    if not root.exists() or not root.is_dir():
        print("⚠️ That folder doesn't exist or isn't a directory!")
        return

    moves = []
    for item in root.iterdir():
        if item.is_dir():
            # skip folders (we’re only sorting files)
            continue

        ext = item.suffix
        category = pick_category(ext)
        dest_dir = root / category

        # If you want to sort by month, add that subfolder too.
        if by_date:
            dest_dir = dest_dir / month_stamp(item)

        dest_dir.mkdir(parents=True, exist_ok=True)

        dest_path = unique_path(dest_dir / item.name)

        if item.resolve() == dest_path.resolve():
            continue

        moves.append((item, dest_path))

    if not moves:
        print("✨ Nothing to move. Folder is already organized!")
        return

    print("\n📋 Here’s what will happen:")
    for src, dst in moves:
        print(f"  {src.name}  →  {dst.relative_to(root)}")

    if dry_run:
        print("\n💡 This was a *dry run* (preview).")
        print("   Re-run with --apply to actually move the files.")
        return

    print("\n🚀 Moving files now...\n")
    for src, dst in moves:
        try:
            print(f"Moving: {src.name}")
            shutil.move(str(src), str(dst))
        except Exception as e:
            print(f"⚠️  Couldn’t move {src.name}: {e}")
    print("\n✅ All done! Your files are now neatly organized.")

def main():
    # argparse lets the script accept options from the command line.
    parser = argparse.ArgumentParser(description="A friendly file organizer that explains itself.")
    parser.add_argument("path", nargs="?", default=".", help="Folder to organize (default: current)")
    parser.add_argument("--no-date", action="store_true", help="Don’t sort into YYYY-MM subfolders")
    parser.add_argument("--apply", action="store_true", help="Actually move files (default is dry run)")
    args = parser.parse_args()

    root = Path(args.path).expanduser().resolve()
    print(f"📁 Starting file organizer on: {root}\n")

    organize(
        root=root,
        by_date=not args.no_date,
        dry_run=not args.apply
    )

if __name__ == "__main__":
    main()
