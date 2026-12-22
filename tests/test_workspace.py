#!/usr/bin/env python3
"""Compile real C/C++ implementations against reviewed, shared golden vectors."""

# Guard direct test/build entrypoints before local imports or output creation.
import sys as _storage_sys
_storage_sys.dont_write_bytecode = True
_storage_sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import build_storage as _build_storage
if __name__ == '__main__':
    _build_storage.bootstrap()

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--apple-header', type=Path)
    group.add_argument('--qt-header', type=Path)
    args = parser.parse_args()
    cases = json.loads((ROOT / 'fixtures/workspace.json').read_text())
    adapter = 'apple' if args.apple_header else 'qt' if args.qt_header else 'core'
    header = args.apple_header or args.qt_header or ROOT / 'include/deskport/workspace.h'
    host_floor = 'dp_desktop_workspace_for_host' if adapter == 'qt' else 'dp_workspace_for_host'
    saver = 'dp_desktop_workspace_for_saver' if adapter == 'qt' else 'dp_workspace_for_saver'
    lines = [f'#include "{header.resolve()}"', '#include <stdio.h>', 'int main(void) {']
    for case in cases:
        def literal(value):
            return {'nan': 'NAN', 'inf': 'INFINITY'}.get(str(value), str(value))
        width, height, scale = map(literal, case['pixels'])
        expected = case[adapter]
        if adapter == 'qt':
            # Qt's public adapter takes integer pixels; nonfinite tests target C/Apple.
            if isinstance(case['pixels'][0], str) or isinstance(case['pixels'][1], str):
                continue
            call = f'DeskPortDisplay::forClient(QSize({width}, {height}), {scale})'
            values = ['s.pixels.width()', 's.pixels.height()', 's.scale']
            declaration = 'const auto'
        else:
            call = (f'DPWorkspaceForViewport(({width}) / ({scale}), ({height}) / ({scale}), {scale})'
                    if adapter == 'apple' else f'dp_workspace_from_pixels({width}, {height}, {scale})')
            values = ['s.width', 's.height', 's.scale']
            declaration = 'const DPWorkspace'
        checks = ' && '.join(f'{value} == {number}' for value, number in zip(values, expected))
        lines.append(f'{{ {declaration} s = {call}; if (!({checks})) {{ fprintf(stderr, "FAIL: {case["name"]}\\n"); return 1; }} }}')
    if adapter == 'core':
        for size, valid in [([640,360,1],1),([7680,4320,2],1),([638,360,1],0),([640,362,1],0),([1920,1080,3],0),([7684,4320,2],0),([640,356,1],0)]:
            lines.append(f'{{ DPWorkspace s = {{{",".join(map(str,size))}}}; if (dp_workspace_valid(s) != {valid}) return 2; }}')
    if adapter == 'core':
        lines.append("""
        { const DPWorkspace request={1300,748,2};
          const DPWorkspace modes[]={{1920,1080,1},{1280,720,1},{1080,1920,1}};
          DPWorkspace s=dp_workspace_select_mode(request,NULL,0);
          if(s.width!=1300 || s.height!=748 || s.scale!=2) return 20;
          s=dp_workspace_select_mode(request,modes,3);
          if(s.width!=1280 || s.height!=720 || s.scale!=1) return 21;
          const DPWorkspace portrait={1080,1920,2};
          s=dp_workspace_select_mode(portrait,modes,3);
          if(s.width!=1080 || s.height!=1920) return 22;
          if(dp_workspace_valid(dp_workspace_select_mode(request,NULL,1)) ||
             dp_workspace_valid(dp_workspace_select_mode(request,modes,-1)) ||
             dp_workspace_valid(dp_workspace_select_mode(request,modes,97))) return 23;
          const DPWorkspace invalid[]={{1280,720,1},{639,360,1}};
          if(dp_workspace_valid(dp_workspace_select_mode(request,invalid,2))) return 24;
        }
        """)
    if adapter != 'qt':
        for name, pixels, expected in [
            ('phone-ui-density', (1440,2828,3.5), (824,1616,2)),
            ('same-dp-lower-resolution', (1080,2121,2.625), (824,1616,2)),
            ('landscape-ui-density', (2828,1440,3.5), (1616,824,2)),
            ('mobile-protocol-minimum', (600,1200,4), (640,1280,2)),
            ('mobile-protocol-maximum', (16000,9000,2), (7680,4320,2)),
        ]:
            w,h,d=pixels
            call=(f'DPWorkspaceForMobileViewport({w}/{d},{h}/{d},{d})' if adapter=='apple'
                  else f'dp_workspace_from_ui_pixels({w},{h},{d})')
            checks=' && '.join(f's.{key}=={val}' for key,val in zip(('width','height','scale'),expected))
            lines.append(f'{{ DPWorkspace s={call}; if (!({checks})) {{fprintf(stderr,"FAIL {name}\\n"); return 3;}} }}')
        # Reviewed final-size examples also exercise protocol limits and identity.
        for base,factor,expected in [
            ((1920,1080,2),1.5,(1280,720,2)),
            ((1920,1080,2),0.5,(3840,2160,2)),
            ((2316,1152,2),1.3,(1784,888,2)),
            ((824,1616,2),1.5,(640,1256,2)),
            ((7680,4320,2),0.5,(7680,4320,2)),
            ((1920,1080,2),1.1,(1920,1080,2)),
            ((1920,1080,2),'NAN',(1920,1080,2)),
            ((640,360,1),1.5,(640,360,1)),
        ]:
            checks=' && '.join(f's.{key}=={val}' for key,val in zip(('width','height','scale'),expected))
            lines.append(f'{{ DPWorkspace b={{{",".join(map(str,base))}}}; DPWorkspace s=dp_workspace_adjust(b,{factor}); if (!({checks})) return 4; }}')
    # One host floor for macOS, Windows and Linux; portrait swaps the axes.
    for base,expected in [((824,1616,2),(1200,2356,2)),((1616,824,2),(2356,1200,2)),
                          ((780,1688,2),(1200,2600,2)),((1080,1920,2),(1200,2136,2)),
                          ((960,540,2),(2136,1200,2)),((1920,1080,2),(2136,1200,2)),
                          ((2548,1380,2),(2548,1380,2)),((2560,1440,2),(2560,1440,2)),
                          ((640,360,1),(1068,600,1)),((0,0,0),(0,0,0)),
                          ((640,4320,2),(0,0,0))]:
        checks=' && '.join(f's.{key}=={val}' for key,val in zip(('width','height','scale'),expected))
        lines.append(f'{{ DPWorkspace b={{{",".join(map(str,base))}}}; DPWorkspace s={host_floor}(b); if (!({checks})) return 5; }}')
        if adapter != 'qt':
            for alias in ('dp_workspace_for_macos','dp_workspace_for_windows'):
                lines.append(f'{{ DPWorkspace b={{{",".join(map(str,base))}}}; DPWorkspace s={alias}(b); if (!({checks})) return 6; }}')
    # Data saver: shared mobile contract keeps 1x within protocol minimums;
    # desktop contract preserves native HiDPI backing scale for sharp static text.
    if adapter == 'core':
        for base,expected in [((4080,2456,2),(2040,1228,1)),((2560,1440,1),(2560,1440,1)),
                              ((1300,748,2),(652,376,1)),((1280,720,2),(640,360,1)),
                              ((1000,720,2),(640,464,1)),((640,360,2),(640,360,1)),
                              ((0,0,0),(0,0,0)),((1920,1080,3),(0,0,0))]:
            checks=' && '.join(f's.{key}=={val}' for key,val in zip(('width','height','scale'),expected))
            lines.append(f'{{ DPWorkspace b={{{",".join(map(str,base))}}}; DPWorkspace s={saver}(b); if (!({checks})) return 11; }}')
    if adapter == 'qt':
        for base,expected in [((5120,2880,2),(5120,2880,2)),((4080,2456,2),(4080,2456,2)),
                              ((2560,1440,1),(2560,1440,1)),((640,360,2),(640,360,2)),
                              ((0,0,0),(0,0,0)),((1920,1080,3),(0,0,0))]:
            checks=' && '.join(f's.{key}=={val}' for key,val in zip(('width','height','scale'),expected))
            lines.append(f'{{ DPWorkspace b={{{",".join(map(str,base))}}}; DPWorkspace s={saver}(b); if (!({checks})) return 11; }}')
        lines.append('{ const auto s=DeskPortDisplay::forDataSaver({QSize(4080,2456),2}); if(s.pixels!=QSize(4080,2456)||s.scale!=2) return 12; }')
        lines.append('{ const auto s=DeskPortDisplay::adjusted(DeskPortDisplay::forDataSaver({QSize(1920,1080),2}),1.0); if(s.pixels!=QSize(2136,1200)||s.scale!=2) return 13; }')
        lines.append('{ const auto s=DeskPortDisplay::adjusted({QSize(1920,1080),2},1.0); if(s.pixels!=QSize(2136,1200)||s.scale!=2) return 7; }')
        lines.append('{ const auto s=DeskPortDisplay::adjusted({QSize(1080,1920),2},1.0); if(s.pixels!=QSize(1200,2136)||s.scale!=2) return 8; }')
        lines.append('{ const auto s=DeskPortDisplay::adjusted({QSize(780,1688),2},1.0); if(s.pixels!=QSize(1200,2600)||s.scale!=2||s.limited) return 9; }')
        lines.append('{ const auto s=DeskPortDisplay::adjusted({QSize(1920,1080),2},1.5); if(s.pixels!=QSize(2136,1200)||!s.limited) return 10; }')
    lines += ['return 0;', '}']
    with tempfile.TemporaryDirectory(prefix='deskport-core-') as tmp:
        work = Path(tmp)
        if adapter == 'qt':
            (work/'main.cpp').write_text('\n'.join(lines) + '\n')
            (work/'test.pro').write_text('QT = core\nCONFIG += console c++17\nCONFIG -= app_bundle\nSOURCES = main.cpp\nTARGET = workspace\n')
            subprocess.run([os.environ.get('DESKPORT_QMAKE', 'qmake'), 'test.pro'],cwd=work,check=True,stdout=subprocess.DEVNULL)
            subprocess.run(['make','-j2'],cwd=work,check=True,stdout=subprocess.DEVNULL)
            subprocess.run([str(work/'workspace')],check=True)
        else:
            for language, compiler, standard in [('c',os.environ.get('CC','/usr/bin/clang' if sys.platform=='darwin' else 'cc'),'c11'),
                                                  ('cpp',os.environ.get('CXX','/usr/bin/clang++' if sys.platform=='darwin' else 'c++'),'c++17')]:
                # Apple adapter contains existing C compound literals; exercise it as C.
                if adapter == 'apple' and language == 'cpp': continue
                source=work/f'main.{language}'; source.write_text('\n'.join(lines) + '\n')
                binary=work/language
                subprocess.run([compiler,f'-std={standard}','-Wall','-Wextra','-Werror','-pedantic',
                                '-fsanitize=undefined,address',str(source),'-lm','-o',str(binary)],check=True)
                subprocess.run([str(binary)],check=True)
    print(f'PASS: {adapter} workspace contract ({len(cases)} vectors; Qt skips nonfinite pixel inputs)')

if __name__ == '__main__': main()
