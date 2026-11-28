#!/usr/bin/env python3
"""Build the server-only item lock with cached Forge APIs and official->SRG mappings."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile
from forge_resources import canonical_jar

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(args):
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    java, javac = [args.java_home / 'bin' / name for name in ('java', 'javac')]
    dependencies = [args.minecraft] + sorted(args.libraries.rglob('*.jar'))
    if not dependencies or not args.mapping.is_file() or not args.renamer.is_file():
        raise ValueError('Cached Forge APIs, mappings and renamer required')
    cp = os.pathsep.join(str(p.resolve()) for p in dependencies)
    reports = {}
    prod_classes = None
    for name, source in [('PSA-Item-Lock-1.0', ROOT/'compat/item-lock'),
                         ('PSA-Item-Lock-Test-1.0', ROOT/'tests/forge-item-lock')]:
        if not source.exists(): continue
        classes = out / (name+'-classes'); classes.mkdir()
        classpath = cp if prod_classes is None else str(prod_classes)+os.pathsep+cp
        command = [str(javac), '--release', '17', '-encoding', 'UTF-8', '-proc:none',
                   '-cp', classpath, '-d', str(classes)]
        command += [str(p) for p in sorted(source.rglob('*.java'))]
        result = subprocess.run(command, capture_output=True, text=True)
        (out/(name+'-compile.log')).write_text(result.stdout+result.stderr)
        result.check_returncode()
        if prod_classes is None: prod_classes = classes
        raw = out/(name+'-dev.jar')
        with zipfile.ZipFile(raw, 'x') as archive:
            mixin = 'MixinConfigs: psa-item-lock.mixins.json\n' if name=='PSA-Item-Lock-1.0' else ''
            archive.writestr('META-INF/MANIFEST.MF', 'Manifest-Version: 1.0\nFMLModType: MOD\n'+mixin+'\n')
            for p in sorted(classes.rglob('*.class')): archive.write(p,p.relative_to(classes).as_posix())
            for p in sorted((source/'resources').rglob('*')):
                if p.is_file(): archive.write(p,p.relative_to(source/'resources').as_posix())
        remapped = out/(name+'-srg.jar')
        result = subprocess.run([str(java), '-jar', str(args.renamer), '--input', str(raw),
            '--output', str(remapped), '--map', str(args.mapping), '--lib', str(args.minecraft),
            '--threads', '2'], capture_output=True, text=True)
        (out/(name+'-remap.log')).write_text(result.stdout+result.stderr)
        result.check_returncode()
        target = out/(name+'.jar')
        receipt = canonical_jar(remapped, target)
        reports[name] = dict(receipt, source_sha256={str(p.relative_to(ROOT)):sha(p)
                             for p in sorted(source.rglob('*')) if p.is_file()})
    receipt = {'artifacts':reports, 'minecraft_sha256':sha(args.minecraft),
               'mapping_sha256':sha(args.mapping), 'renamer_sha256':sha(args.renamer),
               'libraries_sha256':{str(p.relative_to(args.libraries)):sha(p) for p in dependencies[1:]}}
    (out/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps({'output':str(out),'artifacts':{k:v['sha256'] for k,v in reports.items()}}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('java-home','minecraft','libraries','mapping','renamer','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    build(parser.parse_args())
