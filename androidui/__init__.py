"""MD Studio for Android (Phase F): the Kivy port.

The package splits cleanly in two, mirroring the desktop architecture:

- ``androidui.flow`` — pure logic (folder navigation, scanning, batch
  execution helpers). No Kivy imports; testable on any platform.
- ``androidui.app`` — the Kivy UI. Thin by design: it draws widgets and
  moves work between threads, delegating every decision to ``flow`` and the
  shared ``core/`` logic the desktop build uses.
"""