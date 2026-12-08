"""Built-in sections. Each module is an example of how to write a plugin."""

from .debug import DebugSection
from .firmware import FirmwareSection
from .hooks import HooksSection
from .interfaces import InterfacesSection
from .logging import LoggingSection
from .machine import MachineSection
from .simulation import SimulationSection
from .snippets import SnippetsSection
from .variables import VariablesSection

# Listed explicitly (not discovered) so packagers like PyInstaller see the imports.
BUILTIN_SECTIONS = [
    MachineSection,
    FirmwareSection,
    InterfacesSection,
    LoggingSection,
    HooksSection,
    DebugSection,
    SimulationSection,
    VariablesSection,
    SnippetsSection,
]
