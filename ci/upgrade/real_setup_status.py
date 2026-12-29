"""Negative tests for the actual x64 installer on disposable hosted runners."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import time

import win32con as wc
import win32file
import win32gui as gui
import win32process

if os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
    raise RuntimeError('Only use disposable GitHub-hosted runners')
host = Path('C:/Program Files/OpenCPN')
if host.exists():
    raise RuntimeError('Expected a clean runner')
setup, = Path.cwd().glob('*_setup_x64.exe')
print('Installer SHA256', hashlib.sha256(setup.read_bytes()).hexdigest())


def visible_windows(pid):
    windows = []

    def add(hwnd, _):
        if gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
            windows.append(hwnd)

    gui.EnumWindows(add, None)
    return windows


def cancel():
    process = subprocess.Popen([str(setup)])
    deadline = time.monotonic() + 100
    clicked = set()
    seen = set()
    try:
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(.2)
            for hwnd in visible_windows(process.pid):
                children = []
                gui.EnumChildWindows(hwnd, lambda h, _: children.append(h), None)
                visible = [c for c in children if gui.IsWindowVisible(c)]
                buttons = {gui.GetWindowText(c).replace('&', '').strip().lower(): c
                           for c in visible if gui.GetClassName(c) == 'Button' and gui.IsWindowEnabled(c)}
                caption = gui.GetWindowText(hwnd)
                state = (caption, tuple(buttons))
                if state not in seen:
                    seen.add(state)
                    print('Setup dialog', state)
                if 'opencpn' not in caption.lower():
                    continue
                if 'ok' in buttons and any(gui.GetClassName(c) == 'ComboBox' for c in visible):
                    action = 'ok'
                elif 'cancel' in buttons and any(b.startswith('next') for b in buttons):
                    action = 'cancel'
                elif 'cancel' in clicked and 'yes' in buttons and any(
                        'quit' in gui.GetWindowText(c).lower() for c in visible):
                    action = 'yes'
                else:
                    continue
                if action not in clicked:
                    print('Setup button', action)
                    gui.PostMessage(buttons[action], wc.BM_CLICK, 0, 0)
                    clicked.add(action)
                    break
        code = process.wait(timeout=5)
        print('Setup cancellation returned', code, 'installation present', host.exists())
        assert 'cancel' in clicked and code == 1 and not host.exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def blocked():
    host.mkdir()
    target = host / 'wxmsw34u_core_vc14x_x64.dll'
    marker = b'setup failure test'
    target.write_bytes(marker)
    handle = win32file.CreateFile(str(target), wc.GENERIC_READ, wc.FILE_SHARE_READ,
                                  None, wc.OPEN_EXISTING, 0, None)
    try:
        code = subprocess.run([str(setup), '/S'], timeout=150).returncode
    finally:
        handle.Close()
    print('After setup', len(list(host.iterdir())), 'files in target', list(host.parent.glob('OpenCPN*/opencpn.exe')))
    print('Setup with locked DLL returned', code, 'marker intact', target.read_bytes() == marker)
    assert code == 2 and target.read_bytes() == marker


def probe():
    source = Path('locked-test.nsi')
    source.write_text(r'''Unicode true
RequestExecutionLevel highest
Name "Write error test"
OutFile "probe.exe"
Section
  SetOutPath "$EXEDIR"
  ClearErrors
  File /oname=probe.txt "locked-test.nsi"
  IfErrors 0 +2
    Abort
SectionEnd
''')
    subprocess.run([os.environ['ProgramFiles(x86)']+'/NSIS/makensis.exe','/V2',str(source)], check=True)
    Path('probe.txt').write_text('placeholder')
    handle = win32file.CreateFile('probe.txt',wc.GENERIC_READ,wc.FILE_SHARE_READ,None,wc.OPEN_EXISTING,0,None)
    try:
        code = subprocess.run([str(Path('probe.exe').resolve()), '/S'], timeout=30).returncode
    finally:
        handle.Close()
    print('Probe with locked file and IfErrors returned',code)
    assert code==2

{'cancel': cancel, 'blocked': blocked, 'probe': probe}[sys.argv[1]]()
