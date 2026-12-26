"""VICTUS Core.

The Core never imports Qt, never imports an Android type, and never imports a
UI framework. Every surface (desktop QML, PWA, CLI) is a client of the same
typed contract in `victus.protocol`.

Architecture rules enforced by this package layout (see docs/adr/):
  1. `events` is the only source of truth. All state is derived from the log.
  2. `kernel` decides if an action may run. No other module may grant authority.
  3. `gateway` is the only place a model provider is named.
  4. `skills` declare capabilities; they never check their own permissions.
"""

__version__ = "1.0.0"
