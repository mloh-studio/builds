import importlib
import inspect
import pkgutil

from langchain_core.tools import BaseTool


def all_tools() -> list[BaseTool]:
    tools: list[BaseTool] = []
    for module in pkgutil.iter_modules(__path__):
        mod = importlib.import_module(f"{__name__}.{module.name}")
        for _, obj in inspect.getmembers(mod, lambda o: isinstance(o, BaseTool)):
            if obj not in tools:
                tools.append(obj)
    return tools
