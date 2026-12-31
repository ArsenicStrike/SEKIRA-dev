import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def load_boundary_checker() -> ModuleType:
    script = Path(__file__).resolve().parents[2] / "scripts" / "check_boundaries.py"
    spec = importlib.util.spec_from_file_location("check_boundaries", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("relative_path", "source", "should_fail"),
    [
        (
            "backend/sekira/modules/mission/application/use_case.py",
            "from sekira.modules.planning import plan\n",
            False,
        ),
        (
            "backend/sekira/modules/mission/application/use_case.py",
            "from sekira.modules.planning.adapters import store\n",
            True,
        ),
        (
            "backend/sekira/modules/mission/application/use_case.py",
            "from sekira.modules.planning import adapters\n",
            True,
        ),
        (
            "backend/sekira/modules/mission/application/use_case.py",
            "from sekira.app.config import Settings\n",
            True,
        ),
        (
            "backend/sekira/platform/persistence/store.py",
            "from sekira.modules.mission import port\n",
            True,
        ),
        (
            "backend/sekira/modules/mission/domain/rule.py",
            "import fastapi\n",
            True,
        ),
        (
            "backend/sekira/modules/mission/domain/rule.py",
            "from sekira.modules.mission.application import service\n",
            True,
        ),
        (
            "backend/sekira/modules/mission/application/use_case.py",
            "from sekira.modules.mission.adapters import store\n",
            True,
        ),
    ],
)
def test_boundary_rules(tmp_path: Path, relative_path: str, source: str, should_fail: bool) -> None:
    checker = load_boundary_checker()
    root = tmp_path
    package_root = root / "backend" / "sekira"
    path = root / relative_path
    path.parent.mkdir(parents=True)
    path.write_text(source, encoding="utf-8")
    checker.ROOT = root
    checker.PACKAGE_ROOT = package_root
    errors = checker.check_file(path)
    assert bool(errors) is should_fail
