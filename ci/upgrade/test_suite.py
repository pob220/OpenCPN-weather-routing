"""Reproduce an actual catalogue update on an empty, disposable Windows runner."""
import os, sys, time, ctypes, json, hashlib, re, shutil, subprocess, tarfile, traceback
from pathlib import Path
import xml.etree.ElementTree as ET
assert sys.platform == 'win32' and (os.environ.get('CIRCLECI') == 'true' or os.environ.get('GITHUB_ACTIONS') == 'true')
assert not os.environ.get('OCPN_KEEP_PLUGINS')
import win32gui as gui, win32process, win32con as C
from pywinauto.controls.common_controls import ListViewWrapper
from pywinauto.controls.hwndwrapper import HwndWrapper
from pywinauto import handleprops
from pywinauto.keyboard import send_keys
ctypes.windll.kernel32.SetErrorMode(3)
mode=sys.argv[1]
positive=mode.startswith('upgrade')
root=Path(__file__).resolve().parent
out=Path('reports').resolve()
out.mkdir()
host=Path('C:/Program Files/OpenCPN') if mode.endswith('-setup') else Path('test-host').resolve()
profile=Path(os.environ['PROGRAMDATA'])/'opencpn'
log=profile/'opencpn.log'
cfg=profile/'opencpn.ini'
store=profile/'plugins/install_data'
cache=profile/'plugins/cache/tarballs'
assert not host.exists() and not cfg.exists() and not store.exists()
profile.mkdir(exist_ok=True)
report=dict(mode=mode)
proc=None
def record(k,v):
    report[k]=v
    (out/'evidence.json').write_text(json.dumps(report,indent=2))
    print(k,v,flush=True)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def fetch(url,dst,expected):
    subprocess.run(['curl.exe','-fsSL','--retry','3','--max-time','150',url,'-o',str(dst)],check=True)
    assert sha(dst)==expected, (url,sha(dst))
def package(name,expected):
    xml=ET.parse(root/(name+'.xml')).getroot()
    url=xml.findtext('tarball-url').strip()
    arc=Path(url.split('/')[-1]).resolve()
    fetch(url,arc,expected)
    with tarfile.open(arc) as t:
        dll,=[x for x in t if x.name.endswith('/xgrib_pi.dll')]
        checksum=hashlib.sha256(t.extractfile(dll).read()).hexdigest()
        assert t.extractfile('metadata.xml').read().replace(b'\r\n',b'\n')==(root/(name+'.xml')).read_bytes().replace(b'\r\n',b'\n')
    record(name,dict(url=url,archive=expected,dll=checksum))
    return arc,checksum
def catalogue(name):
    doc=ET.fromstring('<plugins><version>0.0.0</version><date>2026-12-29 14:41</date></plugins>')
    doc.append(ET.parse(root/(name+'.xml')).getroot())
    ET.ElementTree(doc).write(profile/'ocpn-plugins.xml',encoding='utf-8',xml_declaration=True)
def cmd(*args):
    r=subprocess.run([host/'opencpn-cmd.exe',*args],cwd=host,capture_output=True,timeout=360)
    print(args,r.returncode,(r.stdout+r.stderr).decode(errors='replace')[-900:])
    r.check_returncode()
def text(h):
    try:return handleprops.text(h).strip().replace('&','')
    except Exception:return ''
def windows(h=None,visible=True):
    a=[]
    def add(w,_):
        if win32process.GetWindowThreadProcessId(w)[1]==proc.pid and (not visible or gui.IsWindowVisible(w)): a.append(w)
        return True
    if h:gui.EnumChildWindows(h,add,None)
    else:gui.EnumWindows(add,None)
    return a
def describe():
    lines=[]
    for w in windows():
        for h in [w]+windows(w):
            lines.append(str((h,gui.GetParent(h),gui.GetClassName(h),text(h)[:130],gui.IsWindowEnabled(h),gui.GetWindowRect(h))))
    return '\n'.join(lines)
def wait(f,limit=15):
    until=time.monotonic()+limit
    while time.monotonic()<until:
        val=f()
        if val:return val
        if proc and proc.poll() is not None: raise RuntimeError('host exited '+str(proc.returncode))
        time.sleep(.25)
    raise RuntimeError('Timeout: '+str(f))
def named(pattern,parent=None,kind=None):
    return next((h for h in windows(parent) if (not kind or gui.GetClassName(h).lower()==kind.lower()) and re.search(pattern,text(h),re.I)),None)
def click(h):
    print('press',text(h)[:80],flush=True)
    assert gui.IsWindowEnabled(h)
    if gui.GetClassName(h).lower()=='button':gui.PostMessage(h,C.BM_CLICK,0,0)
    else:
        gui.PostMessage(h,C.WM_LBUTTONDOWN,1,0x00050005)
        gui.PostMessage(h,C.WM_LBUTTONUP,0,0x00050005)
    time.sleep(.6)
def inspect_disk(label):
    v=store/'xgrib.version'
    files=store/'xgrib.files'
    paths=[Path(os.environ['LOCALAPPDATA'])/'opencpn/plugins/xgrib_pi.dll']+list(profile.rglob('xgrib_pi.dll'))+list(host.rglob('xgrib_pi.dll'))
    if files.exists():
        paths += [Path(s.strip()) for s in files.read_text(errors='replace').splitlines() if s.strip().lower().endswith('xgrib_pi.dll')]
        print(label,'manifest SHA256',sha(files))
    state=dict(version=v.read_text().strip() if v.exists() else None,manifest=files.exists(),
               dlls={str(p):sha(p) for p in set(paths) if p.is_file()},
               imported=(store/'imports/xgrib.xml').exists(),cached=[p.name for p in cache.glob('*xgrib*')])
    record(label,state)
    return state
def logs():return log.read_text(errors='replace') if log.exists() else ''
def start(label):
    global proc
    if log.exists():log.unlink()
    proc=subprocess.Popen([host/'opencpn.exe','--no_opengl'],cwd=host,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT)
    def ready():
        for w in windows():
            if gui.GetClassName(w)!='#32770':continue
            title=gui.GetWindowText(w)
            msg=' '.join(text(h) for h in windows(w) if gui.GetClassName(h)=='Static')
            print('startup notice',title,msg[:240])
            if title=='Safe Restart':
                b=named('^Normal start$',w,'Button')
            elif title=='OpenCPN Info' or 'plugin' in msg.lower() or 'xgrib' in msg.lower():
                b=named('^OK$|^Close$',w,'Button')
            else:continue
            if b:click(b)
        return 'Finalize Canvases' in logs()
    wait(ready,60)
    time.sleep(1.7)
    ready()
    lines=[l for l in logs().splitlines() if 'xgrib' in l.lower() or 'wxWidgets version' in l]
    print(label,*lines[-10:],sep='\n')
    record(label+'-started',bool(re.search(r'Calling LateInit PlugIn:.*xgrib_pi\.dll',logs(),re.I)))
def stop(label):
    subprocess.run([host/'opencpn.exe','--remote','--quit'],cwd=host,timeout=20,check=True)
    code=proc.wait(timeout=30)
    shutil.copyfile(log,out/(label+'.log'))
    record(label+'-exit',code)
    assert code==0
def menu_cmd(menu):
    for i in range(gui.GetMenuItemCount(menu)):
        s=ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetMenuStringW(menu,i,s,256,C.MF_BYPOSITION)
        child=ctypes.windll.user32.GetSubMenu(menu,i)
        if child:
            found=menu_cmd(child)
            if found:return found
        elif s.value.replace('&','').lower().startswith('options'):
            return ctypes.windll.user32.GetMenuItemID(menu,i)
def options():
    main=wait(lambda:next((w for w in windows() if gui.GetMenu(w)),None))
    action=menu_cmd(gui.GetMenu(main))
    print('options command',action)
    if action:gui.PostMessage(main,C.WM_COMMAND,action,0)
    else:
        HwndWrapper(main).set_focus()
        send_keys('^,')
    dlg=wait(lambda:named('Options'))
    time.sleep(.8)
    if named('^Import plugin',dlg,'Button'):return dlg
    for ctl in windows(dlg):
        if gui.GetClassName(ctl)!='SysListView32':continue
        view=ListViewWrapper(ctl)
        labels=[view.get_item(i).text() for i in range(view.item_count())]
        print('tabs',labels)
        if 'Plugins' in labels or len(labels)==6:
            ix=labels.index('Plugins') if 'Plugins' in labels else 5
            view.get_item(ix).select()
            time.sleep(.7)
            if not named('^Import plugin',dlg,'Button'):
                box=view.get_item_rect(ix)
                gui.PostMessage(ctl,C.WM_LBUTTONDOWN,1,((box.top+12)<<16)+box.left+10)
                gui.PostMessage(ctl,C.WM_LBUTTONUP,0,((box.top+12)<<16)+box.left+10)
            break
    time.sleep(1)
    return dlg

def update():
    dlg=options()
    item=wait(lambda:named('^xGRIB$',dlg))
    action=lambda:named('^(Update to|Upgrade to).*0.6.2' if positive else '^Downgrade',dlg,'Button')
    if not action():click(gui.GetParent(item))
    button=wait(action)
    record('offer',text(button))
    (out/'offer.txt').write_text(describe())
    click(button)
    manager=wait(lambda:named('^Plugin Manager$'))
    assert wait(lambda:named(r'^xGRIB\s+0[.]6[.]2[.]0$' if positive else r'^xGRIB\s+0[.]6[.]0[.]0$',manager))
    confirm=wait(lambda:named('^(Update|Install|Downgrade)$',manager,'Button'))
    (out/'confirm.txt').write_text(describe())
    click(confirm)
    end=time.monotonic()+360
    dialogs=[]
    while time.monotonic()<end:
        popup=named('^Installation complete$|^OpenCPN Info$|^Installation error$')
        if popup:
            msg=' '.join([text(popup)]+[text(h) for h in windows(popup)])[:512]
            dialogs.append(msg)
            record('messages',dialogs)
            inspect_disk('dialog-'+str(len(dialogs)))
            ok=named('^OK$',popup,'Button')
            if ok:click(ok)
            else:gui.PostMessage(popup,C.WM_CLOSE,0,0)
            if 'not compatible' in msg or 'error' in msg.lower():break
        if gui.IsWindowEnabled(dlg) and 'Installing xGRIB' in logs() and not popup:break
        time.sleep(.2)
    time.sleep(2)
    inspect_disk('after-update')
    if not ctypes.windll.user32.SendMessageTimeoutW(dlg,0,0,0,2,3500,None):
        record('options-responding',False)
        proc.kill()
        proc.wait(timeout=15)
        shutil.copyfile(log,out/'update.log')
        return
    record('options-responding',True)
    (out/'updated.txt').write_text(describe())
    close=wait(lambda:named('^OK$',dlg,'Button'))
    click(close)
    wait(lambda:not gui.IsWindow(dlg) or not gui.IsWindowVisible(dlg))
    time.sleep(.8)
def reject_import(archive):
    before=logs().count('Incompatible Windows x64')
    dlg=options()
    click(wait(lambda:named('^Import plugin',dlg,'Button')))
    chooser=wait(lambda:named('^Select tarball file|^Open$'))
    time.sleep(.9)
    edits=[h for h in windows(chooser) if gui.GetClassName(h)=='Edit']
    print('open file controls',[(text(h),gui.GetClassName(gui.GetParent(h))) for h in edits])
    field=next((h for h in edits if gui.GetClassName(gui.GetParent(h))=='ComboBox'),edits[-1])
    gui.SendMessage(field,C.WM_SETTEXT,0,str(archive))
    click(wait(lambda:named('^Open$',chooser,'Button')))
    popup=wait(lambda:named('^Installation complete$|^OpenCPN Plugin Import Error$'),60)
    msg=' '.join([text(popup)]+[text(h) for h in windows(popup)])[:512]
    record('manual-import',msg)
    assert 'OpenCPN Plugin Import Error' in msg
    assert logs().count('Incompatible Windows x64') > before
    click(wait(lambda:named('^OK$',popup,'Button')))
    time.sleep(1)
    item=wait(lambda:named('^xGRIB$',dlg))
    panel=gui.GetParent(item)
    check=named('^Enabled$',panel,'Button')
    if not check:
        click(panel)
        check=wait(lambda:named('^Enabled$',panel,'Button'))
    enabled=gui.SendMessage(check,C.BM_GETCHECK,0,0)
    record('enabled-after-import',enabled)
    assert enabled
    assert gui.SendMessage(check,C.BM_GETCHECK,0,0)==1
    (out/'recovered.txt').write_text(describe())
    click(wait(lambda:named('^OK$',dlg,'Button')))
    wait(lambda:not gui.IsWindow(dlg) or not gui.IsWindowVisible(dlg))
    time.sleep(1)


plugins = {
    'weather_routing_pi.dll': ('https://output.circle-artifacts.com/output/job/3e03fb55-0fa9-48c1-b1be-75e57c917bbe/artifacts/0/reviewed-publication/weather_routing_pi-1.52.7-msvc-64-x86_64-10.0-MSVC-x64-wx340.tar.gz',
        'f70746182c6aaf7279f4174cdf0e8e7b87ec2f6c03d5dc5ee7fff8d3f4841346'),
    'celestial_navigation_pi.dll': ('https://output.circle-artifacts.com/output/job/3881d972-4ee1-4052-8bfa-3d87bbb19c63/artifacts/0/qualification/celestial_navigation_pi-2.9.20.0-msvc-64-x86_64-10-MSVC-x64.tar.gz',
        'd795d8f62fba9f29b28e11fecee672d0d5879806b034cbe3af04b8b4b51a55fc')}
dlls=Path(os.environ['LOCALAPPDATA'])/'opencpn/plugins'
def cycle(label):
    start(label)
    stop(label)
    assert report[label+'-started']
    assert 'wxWidgets version: wxWidgets 3.4.' in logs()
    record(label+'-chart-safety','Full chart-aware safety available' in logs())
    for dll in [*plugins,'xgrib_pi.dll']:
        for action in ('Loading','Deactivating'):
            assert action+' PlugIn: '+str(dlls/dll) in logs(), (label,action,dll)
    record(label+'-all-three-active',True)


def audit_catalogue():
    results=[]
    for item in json.loads((root/'catalogue.json').read_text()):
        name=item['name']+' '+item['version']
        arc=Path('item.tar.gz').resolve()
        fetch(item['tarball-url'],arc,item['sha256'])
        r=subprocess.run([host/'opencpn-cmd.exe','import-plugin',arc],cwd=host,capture_output=True,timeout=240)
        ok=r.returncode==0 if item['runtime']=='3.4' else (r.returncode==2 and b'Incompatible Windows x64' in r.stderr)
        results.append(dict(name=name,expected=item['runtime'],code=r.returncode,ok=ok,message=r.stderr.decode(errors='replace')[-500:]))
        print(results[-1])
        (out/'catalogue.json').write_text(json.dumps(results,indent=2))
    assert len(results)==36 and all(x['ok'] for x in results)
    record('catalogue-checked',len(results))
    record('result','pass')

def test():
    if mode in ('stock','stock-setup'):
        fetch('https://dl.cloudsmith.io/public/david-register/opencpn-unstable/raw/files/opencpn_5.15.0-0+319.ac7918b_setup_x64.exe',Path('stock.exe'),'e7248fcedc7745fd347f4a65d26e852ce9fadb27ebf91eb92ba42e1acfa5e382')
    record('host',sha(Path('stock.exe')))
    if mode.endswith('-setup'):
        assert os.environ.get('GITHUB_ACTIONS')=='true'
        expected=Path('expected').resolve()
        subprocess.run(['7z','x','-y','-o'+str(expected),'stock.exe'],stdout=subprocess.DEVNULL,check=True)
        install=subprocess.run([str(Path('stock.exe').resolve()),'/S'],timeout=160)
        record('setup-exit',install.returncode)
        binaries=[p.relative_to(expected) for p in expected.rglob('*') if p.suffix.lower() in ('.dll','.exe') and not p.relative_to(expected).parts[0].startswith('$')]
        assert Path('opencpn.exe') in binaries and Path('opencpn-cmd.exe') in binaries
        mismatches=[str(p) for p in binaries if not (host/p).is_file() or sha(host/p)!=sha(expected/p)]
        record('installed-binary-count',len(binaries))
        record('mismatches',mismatches)
        record('uninstaller',[p.name for p in host.glob('Uninstall*.exe')])
        assert not mismatches and report['uninstaller']
        if mode=='stock-setup':
            record('baseline-complete',True)
            return
        assert install.returncode == 0, 'NSIS install reported a failure'
        if mode=='lifecycle-setup':
            marker=profile/'test-keep.txt'
            marker.write_text('preserve')
            uninstaller=host/report['uninstaller'][0]
            entry=Path('uninstall-test.exe').resolve()
            shutil.copyfile(uninstaller,entry)
            # Wait for the actual uninstaller, leaving the test profile in place.
            uninstall=subprocess.run(f'"{entry}" /S /type=1 _?={host}',timeout=150)
            record('uninstall-exit',uninstall.returncode)
            assert uninstall.returncode==0
            assert not (host/'opencpn.exe').exists() and marker.read_text()=='preserve'
            record('profile-preserved',True)
            again=subprocess.run([str(Path('stock.exe').resolve()),'/S'],timeout=160)
            record('reinstall-exit',again.returncode)
            assert again.returncode==0 and marker.read_text()=='preserve'
            assert all(sha(host/p)==sha(expected/p) for p in binaries)
            record('result','pass')
            return
    else:subprocess.run(['7z','x','-y','-o'+str(host),'stock.exe'],stdout=subprocess.DEVNULL,check=True)
    assert (host/'wxmsw34u_core_vc14x_x64.dll').exists()
    if mode=='catalogue':return audit_catalogue()
    new,newsha=package('offered','c15a22d25198bc0fb702068bf42199b8786e4161bac6eca267f8f049ff0eb718')
    binary=(host/'opencpn.exe').read_bytes()
    version=max(re.findall(rb'5\.\d+\.\d+(?:-[A-Za-z0-9._]+)?(?:\+[A-Za-z0-9._]+)?\x00',binary),key=len)[:-1].decode()
    date=max(re.findall(rb'20\d{2}-\d{2}-\d{2}\x00',binary))[:-1].decode()
    cfg.write_text('[Settings]\nConfigVersionString=Version '+version+' Build '+date+'\nNavMessageShown=1\nOpenGL=0\nDisableOpenGL=1\nShowMenuBar=1\nDataConnections=\n[PlugIns/xgrib_pi.dll]\nbEnabled=1\n'+''.join('[PlugIns/'+p+']\nbEnabled=1\n' for p in plugins)+''.join('[PlugIns/'+p.name+']\nbEnabled=0\n' for p in (host/'plugins').glob('*.dll')))

    if positive:
        url='https://github.com/pob220/xgrib_pi/releases/download/windows-wx340-v0.6.1.0/xgrib_pi-0.6.1.0-msvc-64-x86_64-10-MSVC-x64-wx340.tar.gz'
        previous=Path('previous.tar.gz').resolve()
        fetch(url,previous,'8a5dcb296d47b9a5a8278daa7202381f33f36a63e220884bed0d89827a978351')
        with tarfile.open(previous) as t:
            entry=ET.fromstring(t.extractfile('metadata.xml').read())
        # The preview archive has an unexpanded URL template. Use its real
        # GitHub URL in the local catalogue, leaving the package untouched.
        entry.find('tarball-url').text=url
        doc=ET.fromstring('<plugins><version>0.0.0</version><date>2026-12-29 20:09</date></plugins>')
        doc.append(entry)
        ET.ElementTree(doc).write(profile/'ocpn-plugins.xml',encoding='utf-8',xml_declaration=True)
        cmd('install-plugin','xGRIB')
        assert sha(dlls/'xgrib_pi.dll')=='7be6235ac93bcc44f2f84fd7c0a36a1c4cc7771b895b4387564c81bfa3c6c2d9'
        assert inspect_disk('before-upgrade')['version']=='0.6.1.0'
        catalogue('offered')
    else:
        catalogue('offered')
        cmd('install-plugin','xGRIB')
        assert sha(dlls/'xgrib_pi.dll')==newsha
    installers=[]
    for dll,(url,expected) in plugins.items():
        arc=Path(url.split('/')[-1]).resolve()
        fetch(url,arc,expected)
        with tarfile.open(arc) as t:
            obj,=[x for x in t if x.name.endswith('/'+dll)]
            digest=hashlib.sha256(t.extractfile(obj).read()).hexdigest()
        cmd('import-plugin',arc)
        assert sha(dlls/dll)==digest
        record(dll,dict(url=url,archive=expected,dll=digest))
        installers.append(arc)
    if positive:
        if mode=='upgrade-cache':
            cache.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(new,cache/new.name)
        assert (cache/new.name).exists()==(mode=='upgrade-cache')
        start('upgrade')
        assert report['upgrade-started']
        update()
        assert report['options-responding']
        assert 'Installation complete' in str(report['messages'])
        assert 'Installation error' not in str(report['messages'])
        assert report['after-update']['version']=='0.6.2.0'
        stop('upgrade')
        cycle('restart')
        assert report['restart-chart-safety']
        assert sha(dlls/'xgrib_pi.dll')==newsha
        assert not (store/'imports/xgrib.xml').exists()
        record('result','pass')
        return
    if mode in ('routes','routes-setup'):
        import runpy
        inputs={'US5OLMCB.000':'aac0b2bcf77f29739165caec4530ff6ce113bd803602f1b731380afb32831a1e',
                'puget.grb':'6468b2b33316872b99100932c932f3baf58ce7937efc137e27aa974f54615bd4',
                'sea.grb':'f125afaa7474335b6498f0de8f21cd36d22de9cbb1bdd85c5d0b2f7776f6f6e8'}
        Path('fixtures').mkdir()
        for name,digest in inputs.items():
            fetch('https://raw.githubusercontent.com/pob220/OpenCPN-Chart-Aware/e702d8b547133129cc34bafdc92215a06a15ff62/qualification/fixtures/'+name,Path('fixtures')/name,digest)
        runpy.run_path(str(root/'check_chart.py'))
        record('result','pass')
        return
    cycle('baseline')
    if mode!='stock':exercise(new,newsha)
    for arc in installers:cmd('import-plugin',arc)
    cycle('restart')
    for dll in plugins:assert sha(dlls/dll)==report[dll]['dll']
    assert sha(dlls/'xgrib_pi.dll')==newsha
    assert report['baseline-chart-safety'] and report['restart-chart-safety']
    record('result','pass')

def exercise(new,newsha):
    old,_=package('installed','c042ac58aba47b04a41c6ff2bd19ed404faeaab67889c49f4c3ce76d162f8695')
    catalogue('installed')
    watched=[store/('xgrib.'+suffix) for suffix in ['files','version','dirs']]
    watched.extend([dlls/'xgrib_pi.dll',dlls/'eccodes.dll'])
    def snapshot():
        assert not (store/'imports/xgrib.xml').exists()
        return {p.name:sha(p) for p in watched}
    initial=snapshot()
    record('intact',initial)
    def reject(*args,expected=b'Incompatible Windows x64'):
        r=subprocess.run([host/'opencpn-cmd.exe',*args],cwd=host,capture_output=True,timeout=360)
        print(args,r.returncode,(r.stdout+r.stderr)[-500:])
        assert r.returncode==2 and expected in r.stderr
        assert snapshot()==initial
        record('rejected-'+str(args[-1]).split('\\')[-1],True)
    reject('install-plugin','xGRIB')
    reject('import-plugin',old)
    if mode=='cached':
        cache.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(old,cache/old.name)
    assert (cache/old.name).exists()==(mode=='cached')
    start('protected')
    update()
    assert report['options-responding']
    # TaskDialogIndirect on Server 2022 exposes its title and buttons
    # via Win32 but not the DirectUI text. Check the exact logged cause.
    assert 'Installation error' in str(report['messages'])
    assert 'Incompatible Windows x64' in logs()
    assert 'Installation complete' not in str(report['messages'])
    assert snapshot()==initial
    reject_import(old)
    assert snapshot()==initial
    stop('protected')
    cycle('after-rejection')
    if mode=='cached':
        # A tiny synthetic refresh using the genuine 3.4 DLL and two
        # existing data files. Deny sharing on the last file so replacement
        # fails after writing the first file, then check exact restoration.
        import io,win32file
        bad=Path('locked.tar.gz').resolve()
        with tarfile.open(new) as t,tarfile.open(bad,'w:gz') as f:
            members=[m for m in t if m.isfile()]
            def member(n):return next(m for m in members if m.name.endswith('/'+n))
            data=[m for m in members if '/plugins/xgrib_pi/' in m.name and m.size and m.size<50000][:2]
            assert len(data)==2
            for m in [t.getmember('metadata.xml'),member('xgrib_pi.dll'),*data]:
                if m==data[0]:
                    m.size=7
                    f.addfile(m,io.BytesIO(b'changed'))
                else:f.addfile(m,t.extractfile(m))
        a,b=[dlls/m.name.split('/plugins/')[1] for m in data]
        first=sha(a)
        handle=win32file.CreateFile(str(b),win32file.GENERIC_READ,win32file.FILE_SHARE_READ,None,win32file.OPEN_EXISTING,0,None)
        try:reject('import-plugin',bad,expected=b'rename')
        finally:handle.Close()
        assert first==sha(a)
        record('rollback-after-partial-write',True)
        cmd('import-plugin',new)
        assert (store/'imports/xgrib.xml').is_file()
        catalogue('offered')
        cmd('install-plugin','xGRIB')
        assert snapshot()==initial
        record('compatible-replacement',True)
    catalogue('offered')
try:test()
except BaseException:
    traceback.print_exc()
    if proc and proc.poll() is None:
        try:
            dump=describe()
            (out/'failure.txt').write_text(dump)
            print(dump[:3300],dump[-1400:])
        finally:proc.kill()
    if log.exists():shutil.copyfile(log,out/'failure.log')
    raise
