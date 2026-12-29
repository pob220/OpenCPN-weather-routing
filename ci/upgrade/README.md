# Windows x64 compatibility tests

wxWidgets 3.4 is the sole target for official Windows x64 OpenCPN and the x64 plugins tested here. The earlier wxWidgets 3.3.4 builds were experimental. This test suite requires no new builds, releases or ongoing support for that runtime.

The supported xGRIB upgrade goes from 0.6.1 to 0.6.2 on wxWidgets 3.4. The older 0.6.0 archive is a negative test input. An attempted replacement with that incompatible DLL must leave the working 0.6.2 installation and its records intact.

Run setup and Plugin Manager checks only on fresh disposable Windows runners. The setup checks install into Program Files or deliberately block a file there. Plugin checks use a test profile and a controlled catalogue. These workflows do not publish releases.
