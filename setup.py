# SPDX-License-Identifier: GPL-3.0-or-later
"""Everything is in pyproject.toml, except this: an installed copy carries DISCLAIMER.md, which lives at the root."""
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildWithDisclaimer(build_py):
    def run(self):
        super().run()
        if not self.editable_mode:
            self.copy_file("DISCLAIMER.md", str(Path(self.build_lib) / "u2c_customfw" / "DISCLAIMER.md"))


setup(cmdclass={"build_py": BuildWithDisclaimer})
