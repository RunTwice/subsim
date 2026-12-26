from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py


class BuildPyWithHeaders(_build_py):
    def run(self) -> None:
        super().run()
        src_dir = Path(__file__).resolve().parent / "include" / "subsim"
        dst_dir = Path(self.build_lib) / "subsim" / "include" / "subsim"
        if not src_dir.is_dir():
            raise FileNotFoundError(f"expected C++ headers under {src_dir}")
        dst_dir.mkdir(parents=True, exist_ok=True)
        for hdr in sorted(src_dir.glob("*.hpp")):
            shutil.copy2(hdr, dst_dir / hdr.name)


setup(cmdclass={"build_py": BuildPyWithHeaders})
