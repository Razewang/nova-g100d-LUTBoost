"""Rebuild LUTBoost from two clean Git snapshots, test and package the SD files."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT/'upstream.json').read_text('utf8'))


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def snapshot(repo, dest, commit, *paths):
    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),'-c','core.autocrlf=false',*args])
    if not re.fullmatch('[0-9a-f]{40}',commit):
        raise ValueError('Supply a full commit ID')
    if git('rev-parse',commit+'^{commit}').decode().strip() != commit:
        raise ValueError('Missing source commit')
    raw = git('archive','--format=zip',commit,'--',*paths)
    with ZipFile(io.BytesIO(raw)) as z:
        z.extractall(dest)


def prepare(root):
    bridge = root/'developer/s9_bridge'
    # Keep git apply outside the parent repository. All patches are required.
    clean = {**os.environ, 'GIT_CEILING_DIRECTORIES': str(root.parent)}
    patches = sorted((ROOT/'patches').glob('*.patch'))
    for flag in ('--check','--apply'):
        subprocess.run(['git','apply',flag,*map(str,patches)],cwd=root,env=clean,check=True)
    shutil.copytree(ROOT/'extension',bridge,dirs_exist_ok=True)
    shutil.copytree(ROOT/'tests',bridge,dirs_exist_ok=True)
    shutil.copy2(ROOT/'tools/lut_card.py',bridge)
    header = bridge/'sim/preview_version.h'
    text = header.read_text('ascii')
    version, = re.findall(r'^#define NOVA_VERSION "(V[0-9]+(?:\.[0-9]+)+)[^"]*"',text,re.M)
    header.write_text(text + f'''
#ifdef NOVA_FILM_ONLY
#undef NOVA_VERSION
#ifdef NOVA_UI_SD
#define NOVA_VERSION "{version} S9 F175C LB UI2"
#elif defined(NOVA_BROWSE_CACHE)
#define NOVA_VERSION "{version} S9 F175C LB"
#else
#define NOVA_VERSION "{version} S9 F175"
#endif
#endif
''',encoding='ascii')
    dist = root/'dist'
    rel = 'firmware-'+version.lower()+'/NOVALUTS.BIN'
    pack = dist/rel
    entries = {line.split()[1].lstrip('*'):line.split()[0] for line in
               (dist/'SHA256SUMS.txt').read_text('utf8').splitlines() if line.strip()}
    if entries.get(rel) != digest(pack):
        raise ValueError('Missing or mismatched upstream resource pack for '+version)
    return bridge, version, pack


def assemble(work, args):
    port = work/'g100d'
    snapshot(args.port,port,args.commit,'developer','dist','LICENSE','THIRD_PARTY_NOTICES.md')
    snapshot(args.core,work/'nova-main',CONFIG['core'],'developer/src')
    bridge, version, pack = prepare(port)
    if version != "V0.914" or args.commit != CONFIG["tested"]:
        raise ValueError("Multi M1 N9 requires the tested V0.914 snapshot in upstream.json")
    subprocess.run(["git", "apply", "--whitespace=nowarn", str(ROOT/"n9/multi-m1-n9.patch")],
                   cwd=port, check=True, env={**os.environ, "GIT_CEILING_DIRECTORIES": str(port.parent)})
    env = {**os.environ,'NOVA_PACK':str(pack),'PYTHONUTF8':'1'}
    def run(*command):
        subprocess.run([sys.executable,'-B','-u',*map(str,command)],cwd=bridge,env=env,check=True)
    run('arm.py','film175','film175c_ref','film175c')
    build = bridge/'arm/film175c'
    stage = work/'package'
    sd = stage/'SD'
    shutil.copytree(ROOT/'presets/LUTS',sd/'LUTS')
    for name in ('G100DLDR.BIN','NOVALUTS.BIN','NOVAUI.BIN'):
        shutil.copy2(build/name,sd/name)
    run('verify.py',sd,pack)
    # Run the original compatibility suite on ordinary CUBs first. Then build
    # and read back the two optimized lattices through the same ARM executable.
    run(ROOT/'n9/verify_n9.py', bridge, sd)
    files = {p.relative_to(sd).as_posix():digest(p) for p in sorted(sd.rglob('*')) if p.is_file()}
    assert len(files) == 25
    assert len(list((sd/'LUTS').glob('*.CUB'))) == 11
    assert len(list((sd/'LUTCACHE').glob('*.NLP'))) == 11
    assert all(p.stat().st_size == 2048 for p in (sd/'LUTCACHE').glob('*.NLP'))
    assert f'{version} S9 F175C LB UI2 Multi M1 N9'.encode() in (sd/'G100DLDR.BIN').read_bytes()
    assert set(files) == {'G100DLDR.BIN','NOVALUTS.BIN','NOVAUI.BIN'} | {
        'LUTS/'+p.name for p in (sd/'LUTS').glob('*.CUB')} | {
        'LUTCACHE/'+p.stem+'.NLP' for p in (sd/'LUTS').glob('*.CUB')}
    for f in ('LICENSE','THIRD_PARTY_NOTICES.md'):
        shutil.copy2(port/f,stage/f)
    shutil.copytree(port/'developer/licenses',stage/'developer/licenses')
    for f in ('README.md','n9/README.md','n9/fit.json','n9/field.json','n9/matrix.json','n9/custom.json',
              'studio/Gate-LICENSE.txt','studio/Gate-NOTICES.md','studio/使用说明.txt',
              'docs/studio.png','docs/multi-m1.md','docs/header.txt','docs/external-luts.md','docs/ui-bank.md',
              'docs/background.md','tools/lut_card.py','tools/make_background.ps1'):
        (stage/f).parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/f,stage/f)
    metadata = dict(version=version, upstream=CONFIG['repository'], port=args.commit, core=CONFIG['core'],
                    layout=json.loads((build/'result.json').read_text('utf8')),
                    reference_layout=json.loads((build.parent/'film175c_ref/result.json').read_text('utf8')),
                    ui_tests=json.loads((build/'ui-tests.json').read_text('utf8')),
                    input_pack_sha256=digest(pack), sd_sha256=files)
    (stage/'build.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf8',newline='\n')
    (stage/'SHA256SUMS.txt').write_text(''.join(f'{v}  SD/{k}\n' for k,v in files.items()),
                                        encoding='utf8',newline='\n')
    out = ROOT/'out'
    out.mkdir(exist_ok=True)
    archive = out/'nova-g100d-LUTBoost.zip'
    candidate = work/'release.zip'
    with ZipFile(candidate,'w') as z:
        for p in sorted(stage.rglob('*')):
            if p.is_file():
                info = ZipInfo(p.relative_to(stage).as_posix(),(2020,1,1,0,0,0))
                info.external_attr = 0o100644 << 16
                z.writestr(info,p.read_bytes(),compress_type=ZIP_DEFLATED)
    with ZipFile(candidate) as z:
        assert z.testzip() is None
        assert all(sha256(z.read('SD/'+k)).hexdigest() == h for k,h in files.items())
    candidate.replace(archive)
    (out/'SHA256SUMS.txt').write_text(f'{digest(archive)}  {archive.name}\n',encoding='ascii',newline='\n')
    print(version, 'LUTBoost packaged:',digest(archive), 'for', args.commit)


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Python assertions are required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=Path,default=ROOT/'.work/g100d')
    parser.add_argument('--core',type=Path,default=ROOT/'.work/nova-main')
    parser.add_argument('--commit',default=CONFIG['tested'])
    args = parser.parse_args()
    (ROOT/'.work').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/'.work') as work:
        assemble(Path(work),args)
