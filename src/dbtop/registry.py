"""Panel registry: built-in panels plus any installed through the `dbtop.panels` entry point group.

A third-party package can ship panels by declaring, in its pyproject.toml:

    [project.entry-points."dbtop.panels"]
    my_panel = "my_package.panels:MyPanel"     # a Panel subclass, or a module that calls @register
"""

from __future__ import annotations

import importlib
import inspect
import warnings
from importlib.metadata import entry_points
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dbtop.panels.base import Panel

BUILTIN_MODULES = ("dbtop.panels.builtin", "dbtop.panels.project")
_PANELS: dict[str, type[Panel]] = {}
_loaded = False


def register(cls: type[Panel]) -> type[Panel]:
    """Class decorator that makes a Panel available to layouts under `cls.name`."""
    if not cls.name:
        raise ValueError(f"{cls.__name__} needs a non-empty `name`")
    _PANELS[cls.name] = cls
    return cls


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    for module in BUILTIN_MODULES:
        importlib.import_module(module)
    from dbtop.panels.base import Panel

    for ep in entry_points(group="dbtop.panels"):
        try:
            obj = ep.load()
        except Exception as exc:  # a broken plugin must not take the dashboard down
            warnings.warn(f"dbtop: could not load panel plugin {ep.name!r}: {exc}", stacklevel=2)
            continue
        if inspect.isclass(obj) and issubclass(obj, Panel):
            register(obj)


def available() -> dict[str, type[Panel]]:
    _load()
    return dict(_PANELS)


def get(name: str) -> type[Panel]:
    panels = available()
    if name not in panels:
        raise KeyError(f"unknown panel {name!r}; available: {', '.join(sorted(panels))}")
    return panels[name]
