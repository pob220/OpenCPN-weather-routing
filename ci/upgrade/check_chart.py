"""Disposable Windows runner only. Adapted from pob220/OpenCPN-Chart-Aware
e702d8b5 qualification/check.py. Fixtures are test data, not for navigation."""
import json, os, re, shutil, subprocess, time
from pathlib import Path

assert os.environ.get('GITHUB_ACTIONS')=='true'
app=Path('C:/Program Files/OpenCPN') if Path('C:/Program Files/OpenCPN/opencpn.exe').exists() else Path('test-host').resolve()
base=str(Path.cwd())
work=Path.cwd()/'accept'
work.mkdir()
profile=work/'profile'
profile.mkdir()
charts=Path.cwd()/'charts'
charts.mkdir()
data=Path(os.environ['PROGRAMDATA'])/'opencpn'
ini=data/'opencpn.ini'
log=data/'opencpn.log'
settings=ini.read_text()
assert '[PlugIns/grib_pi.dll]\nbEnabled=0' in settings
assert '[PlugIns/xgrib_pi.dll]\nbEnabled=1' in settings
assert '[PlugIns/weather_routing_pi.dll]\nbEnabled=1' in settings
bp=str(work)+'\\'
polar=Path(os.environ['LOCALAPPDATA'])/'opencpn/plugins/weather_routing_pi/data/polars/Example/Test-TWS-0-20+60.pol'
assert polar.is_file(),polar
(work/'boat.xml').write_text('<OpenCPNWeatherRoutingBoat version="1.10"><Polar FileName="'+str(polar)+'" CrossOverPercentage="0"/></OpenCPNWeatherRoutingBoat>')
for f in Path('fixtures').glob('*.grb'):
    shutil.copyfile(f, work/f.name)
config = r"""
ChartQuilting=0
[ChartDirectories]
ChartDir1=CHARTS^
[Canvas]
CanvasConfig=0
[Canvas/CanvasConfig1]
canvasVPLatLon="   47.1502, -123.0040"
canvasVPScale=0.35
canvasInitialdBIndex=0
""".replace("CHARTS",(base+"\\charts").replace('\\','\\\\'))
settings=settings.replace('[PlugIns/xgrib_pi.dll]',config+'\n[PlugIns/xgrib_pi.dll]')
ini.write_text(settings+'\n[PlugIns/WeatherRouting]\nConfigVersion=152\nUseExperimentalChartSafety=1\n')
def run(case):
    if (data/'startcheck.dat').exists():
        (data/'startcheck.dat').replace(data/'previous-exit.dat')
    (profile/'WeatherRoutingConfiguration.xml').write_text('<OpenCPNWeatherRoutingConfiguration version="1.10" creator="test"/>')
    lat,x,y = (47.1502011427,-123.0065063722,-123.0027821592)
    if case=='land': lat,x,y = (47.16718718758,-123.0052961338,-123.0030664589)
    sea = case=='sea'
    if sea: lat,x,y = (53.4,-5.5,-5.3)
    spec = dict(schemaVersion=1,name=case,start=dict(name='West',lat=lat,lon=x),end=dict(name='East',lat=lat,lon=y),
        startTime='2026-09-28T00:00:00Z',departureOptimization=dict(enabled=False),
        environment=dict(useGrib=True,useCurrents=False,allowClimatologyFallback=False),
        route=dict(routingEngine='original',boatFile=bp+'boat.xml',timeStepSeconds=900 if sea else 30,headingStepDegrees=5,maxSwellMeters=0),
        safety=dict(mode='none',enforce=False) if sea else dict(mode='chart',enforce=True,minimumDepthM=100 if case=='deep' else 2,landMarginNm=0))
    (work/'input.json').write_text(json.dumps(spec))
    dest=work/'result.json'
    if dest.exists(): dest.replace(work/'previous-result.json')
    env=dict(os.environ,WR_HEADLESS_ROUTE_TEST='scenario',WR_HEADLESS_SCENARIO=bp+'input.json',
        WR_HEADLESS_OUTPUT=bp+'result.json',WR_HEADLESS_GRIB_FILE=bp+('sea.grb' if sea else 'puget.grb'),
        WR_HEADLESS_TIMEOUT_MS='65000',WR_HEADLESS_DATA_DIR=bp+'profile')
    print('Starting',case,flush=True)
    cmd = [str(app/'opencpn.exe'),'--no_opengl']
    if case in ('sea','water'): cmd.append('-D')
    try:
        ret = subprocess.run(cmd,cwd=app,env=env,timeout=100)
    finally:
        if log.exists():shutil.copyfile(log,Path('reports')/(case+'.log'))
        if dest.exists():shutil.copyfile(dest,Path('reports')/(case+'.json'))
        if not dest.exists() and log.exists(): print(log.read_text(errors='replace')[-2400:])
    result=json.loads(dest.read_text())
    print(case,'exit',ret.returncode,result['status'],result.get('failureReason','')[:260],flush=True)
    assert ret.returncode==0 and result['scenario']==case
    session=log.read_text(errors='replace').split('------- OpenCPN version')[-1]
    assert 'Full chart-aware safety available' in session and 'wxWidgets 3.4.0' in session
    assert 'Got GRIB_APPLY_JSON_CONFIG' in session and 'xgrib_pi.dll' in session
    return result,session

def check(case, failure=None):
    for attempt in range(4):
        result,session=run(case)
        reason=result.get('failureReason','')
        if 'waiting for native ENC' not in reason or case=='missing': break
        time.sleep(2)
    candidate=result['candidates'][0]
    if failure:
        assert result['status']=='failed' and failure in reason
        assert not candidate['route'] and candidate['finalSafety']=='fail'
        if case in ('deep','land'): assert 'US5OLMCB.000' in reason
    else:
        assert result['status']=='complete' and candidate['finalSafety']=='pass' and len(candidate['route'])>=2
        if case!='sea':
            assert re.search(r'WR_VALIDATION_TILE_BATCH .*remaining_missing=0 authoritative_chart=1',session)
            print('Verified final chart check for',len(candidate['route'])-1,'legs',flush=True)

check('sea')
check('missing','no chart coverage')
shutil.copyfile('fixtures/US5OLMCB.000',charts/'US5OLMCB.000')
check('water')
check('deep','charted depth 5.4 m is below the configured minimum 100.0 m')
check('land','on land')
check('repeat')
print('All chart-aware routing tests passed')
