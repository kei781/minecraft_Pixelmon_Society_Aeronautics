#!/usr/bin/env python3
"""Run actual transformed item-lock paths on a fresh loopback-only Forge server."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

CASES={'original_enchants_damage_lore_roundtrip','empty_tag_roundtrip',
       'explicit_empty_nbt_roundtrip','missing_registry_return_preserved','creative_overflow_and_partial_return',
       'malformed_lore_refused_without_mutation','world_q','world_ctrl_q',
       'inventory_throw_0','inventory_throw_1','cursor_outside_0','cursor_outside_1',
       'lock_follows_normal_slot_move','chest_menu_throw','full_inventory_close_persistent_return',
       'unlock_allows_world_drop','unlock_allows_stack_drop','unlocked_cursor_drop_unchanged',
       'unlocked_cursor_single_drop_unchanged','non_op_command_toggle',
       'logout_inventory_cursor_final_disk_save','logout_chest_and_inventory_cursor_final_disk_save',
       'disconnected_toss_fallback_unchanged','death_pending_drop_and_actual_respawn',
       'death_keep_inventory_preserved','death_cursor_drop_after_actual_respawn',
       'death_vanishing_escrow_matches_inventory','dimension_transfer_cursor_preserved',
       'fake_player_direct_toss_unchanged','fake_player_selected_drop_unchanged','fake_player_gui_drop_unchanged'}
TRASH_CASES={'trash_slot_delete_locked','trash_slot_cursor_left_locked','trash_slot_cursor_right_locked',
             'trash_slot_unlock_delete_unchanged','trash_slot_unlock_cursor_unchanged'}


def run(args):
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    (out/'libraries').symlink_to(args.template.resolve()/'libraries',target_is_directory=True)
    shutil.copyfile(args.template/'eula.txt',out/'eula.txt')
    if 'eula=true' not in (out/'eula.txt').read_text():raise ValueError('Existing accepted EULA template required')
    (out/'mods').mkdir()
    profile_count=0
    trash_installed=False
    if args.mod_manifest:
        manifest=json.loads(args.mod_manifest.read_text())
        for name,source in manifest.items():
            if Path(name).name!=name or not name.endswith('.jar'):raise ValueError('Invalid mod file name')
            shutil.copy2(source,out/'mods'/name)
        profile_count=len(manifest)
        trash_installed=any(name.startswith('trashslot-') for name in manifest)
    if args.profile:
        for name in ('config','kubejs','defaultconfigs'):
            if (args.profile/name).is_dir():shutil.copytree(args.profile/name,out/name)
    for p in (args.module,args.probe):shutil.copy2(p,out/'mods'/p.name)
    settings={'layers':[{'block':'minecraft:bedrock','height':1},{'block':'minecraft:dirt','height':2},
                        {'block':'minecraft:grass_block','height':1}],'biome':'minecraft:plains'}
    (out/'server.properties').write_text('server-ip=127.0.0.1\nserver-port=0\nonline-mode=true\n'
        'level-name=item-lock-world\nlevel-type=minecraft:flat\ngenerate-structures=false\n'
        'spawn-animals=false\nspawn-monsters=false\nview-distance=2\nsimulation-distance=2\n'
        'max-players=1\nmax-tick-time=120000\ngenerator-settings='+json.dumps(settings,separators=(',',':'))+'\n')
    command=[str(args.java_home/'bin/java'),'-Xmx'+('6G' if profile_count else '2G'),'-Dpsa.itemlock.test=true',
        '-Dpsa.itemlock.report=item-lock-test.json',
        '@libraries/net/minecraftforge/forge/1.20.1-47.4.20/unix_args.txt','nogui']
    with (out/'console.log').open('w') as log:
        result=subprocess.run(command,cwd=out,stdout=log,stderr=subprocess.STDOUT,timeout=180)
    report=out/'item-lock-test.json'
    if not report.is_file():
        print((out/'console.log').read_text()[-6000:]);raise RuntimeError('Native report missing; not a pass')
    data=json.loads(report.read_text())
    receipt={'server_exit':result.returncode,'profile_mods':profile_count,
             'module_sha256':hashlib.sha256(args.module.read_bytes()).hexdigest(),
             'probe_sha256':hashlib.sha256(args.probe.read_bytes()).hexdigest(),'native_results':data}
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,ensure_ascii=False))
    expected=CASES | (TRASH_CASES if trash_installed else set())
    if (result.returncode or data.get('success') is not True
            or data.get('trashslot_present')!=trash_installed or any(data.get(c)!='PASS' for c in expected)):
        raise RuntimeError('Native item lock verification failed')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('template','java-home','module','probe','output'):parser.add_argument('--'+key,type=Path,required=True)
    parser.add_argument('--mod-manifest',type=Path)
    parser.add_argument('--profile',type=Path)
    run(parser.parse_args())
