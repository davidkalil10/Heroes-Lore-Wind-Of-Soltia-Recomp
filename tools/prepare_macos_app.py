#!/usr/bin/env python3
"""Package Heroes Lore: Wind of Soltia as a self-contained macOS .app bundle + ZIP."""

from __future__ import annotations

import argparse
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_version() -> str:
    updater_h = ROOT / "src" / "platform" / "updater.h"
    if updater_h.exists():
        txt = updater_h.read_text(encoding="utf-8")
        m = re.search(r'#define\s+HL_VERSION_NUM\s+"([^"]+)"', txt)
        if m:
            return m.group(1)
    return "1.0.0"


def otool_deps(binary: Path) -> list[str]:
    out = subprocess.check_output(["otool", "-L", str(binary)], text=True)
    deps: list[str] = []
    for line in out.splitlines()[1:]:
        dep = line.strip().split(" (", 1)[0].strip()
        if not dep:
            continue
        if dep.startswith(("/System/Library/", "/usr/lib/", "@")):
            continue
        deps.append(dep)
    return deps


def resolve_dylib(dep: str, parent_dir: Path) -> Path | None:
    p = Path(dep)
    if p.exists():
        return p.resolve()
    cand = parent_dir / p.name
    if cand.exists():
        return cand.resolve()
    for prefix in ("/opt/homebrew/lib", "/usr/local/lib"):
        c = Path(prefix) / p.name
        if c.exists():
            return c.resolve()
    return None


def bundle_dylibs(exe_path: Path, frameworks_dir: Path) -> None:
    frameworks_dir.mkdir(parents=True, exist_ok=True)
    # Map original real path -> bundled filename
    copied: dict[Path, str] = {}
    queue: list[tuple[Path, Path]] = [(exe_path, exe_path.parent)]

    while queue:
        target, orig_dir = queue.pop(0)
        for dep in otool_deps(target):
            real_dep = resolve_dylib(dep, orig_dir)
            if real_dep is None:
                continue
            dst_name = Path(dep).name
            dst_path = frameworks_dir / dst_name
            if real_dep not in copied:
                if not dst_path.exists():
                    shutil.copy2(real_dep, dst_path)
                    dst_path.chmod(0o755)
                copied[real_dep] = dst_name
                subprocess.run(
                    ["install_name_tool", "-id", f"@executable_path/../Frameworks/{dst_name}", str(dst_path)],
                    check=True,
                )
                queue.append((dst_path, real_dep.parent))
            else:
                dst_name = copied[real_dep]
            subprocess.run(
                [
                    "install_name_tool",
                    "-change",
                    dep,
                    f"@executable_path/../Frameworks/{dst_name}",
                    str(target),
                ],
                check=True,
            )

    # Re-sign every bundled dylib before signing the outer .app
    for dylib in sorted(frameworks_dir.glob("*.dylib")):
        subprocess.run(["codesign", "--force", "--sign", "-", str(dylib)], check=True)


def build_icns(src_icon: Path, out_icns: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        iconset = Path(td) / "HeroesLore.iconset"
        iconset.mkdir()
        for sz in (16, 32, 64, 128, 256, 512):
            subprocess.run(
                ["sips", "-s", "format", "png", "-z", str(sz), str(sz), str(src_icon), "--out", str(iconset / f"icon_{sz}x{sz}.png")],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            sz2 = sz * 2
            subprocess.run(
                ["sips", "-s", "format", "png", "-z", str(sz2), str(sz2), str(src_icon), "--out", str(iconset / f"icon_{sz}x{sz}@2x.png")],
                check=True,
                stdout=subprocess.DEVNULL,
            )
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)], check=True)


def copy_tree_merge(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dst / item.name
        if item.is_dir():
            copy_tree_merge(item, target)
        else:
            shutil.copy2(item, target)


def prepare_macos_app(exe_path: Path, out_dir: Path, keep_app: bool = True) -> Path:
    if not exe_path.exists():
        raise FileNotFoundError(f"macOS binary missing: {exe_path}")

    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    app = out_dir / "HeroesLore.app"
    if app.exists():
        shutil.rmtree(app)

    macos_dir = app / "Contents" / "MacOS"
    res_dir = app / "Contents" / "Resources"
    fw_dir = app / "Contents" / "Frameworks"
    macos_dir.mkdir(parents=True)
    res_dir.mkdir(parents=True)

    dst_exe = macos_dir / "heroes_lore"
    shutil.copy2(exe_path, dst_exe)
    dst_exe.chmod(0o755)

    # Bundle non-system dylibs (SDL2, SDL2_mixer and their Homebrew deps)
    bundle_dylibs(dst_exe, fw_dir)

    # Place assets inside Contents/Resources/assets so bundle code signature seals them cleanly
    assets_dst = res_dir / "assets"
    copy_tree_merge(ROOT / "reference" / "extracted", assets_dst)
    copy_tree_merge(ROOT / "assets", assets_dst)

    # Icon
    icon_src = ROOT / "assets" / "icon.png"
    if not icon_src.exists():
        icon_src = ROOT / "assets" / "logo_512.png"
    if icon_src.exists():
        build_icns(icon_src, res_dir / "HeroesLore.icns")

    version = read_version()
    plist = {
        "CFBundleName": "Heroes Lore: Wind of Soltia",
        "CFBundleDisplayName": "Heroes Lore: Wind of Soltia",
        "CFBundleIdentifier": "com.davidbraga.heroeslore",
        "CFBundleExecutable": "heroes_lore",
        "CFBundleIconFile": "HeroesLore",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.role-playing-games",
    }
    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump(plist, f)

    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)

    zip_path = out_dir / "heroes_lore_macos_arm64.zip"
    if zip_path.exists():
        zip_path.unlink()
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(zip_path)], check=True)

    if not keep_app:
        shutil.rmtree(app)

    print(f"OK: Built {zip_path} (version {version})")
    return zip_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "dist_macos")
    parser.add_argument("--no-keep-app", action="store_true", help="Remove .app after zipping (avoids Launchpad duplicate)")
    args = parser.parse_args()
    prepare_macos_app(args.exe, args.out, keep_app=not args.no_keep_app)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
