"""Stage only browser binaries, their linked libraries and the locked driver, not a profile or project tree."""
import shutil
import subprocess
from pathlib import Path


def stage(root: Path):
    runtime = root / 'browser'
    libs = runtime / 'lib'
    libs.mkdir(parents=True)
    chrome = Path('/opt/google/chrome')
    (runtime / 'locales').mkdir()
    for file in ('chrome', 'chrome_crashpad_handler', 'icudtl.dat', 'resources.pak',
                 'chrome_100_percent.pak', 'chrome_200_percent.pak', 'v8_context_snapshot.bin',
                 'locales/en-US.pak', 'libvk_swiftshader.so', 'libvulkan.so.1', 'vk_swiftshader_icd.json'):
        shutil.copy(chrome / file, runtime / file)
    shutil.copy(shutil.which('node'), runtime / 'node')
    (runtime / 'fonts').mkdir()
    shutil.copy('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', runtime / 'fonts')
    (runtime / 'fonts.conf').write_text(
        '<fontconfig><dir>/browser/fonts</dir><cachedir>/tmp/font-cache</cachedir></fontconfig>')
    for binary in ('chrome', 'chrome_crashpad_handler', 'node'):
        output = subprocess.check_output(['ldd', runtime / binary], text=True, env={'PATH': '/usr/bin:/bin'})
        for line in output.splitlines():
            if ' => ' not in line:
                continue
            name, _, source, *_ = line.split()
            if not Path(source).resolve().is_relative_to('/usr/lib/x86_64-linux-gnu'):
                raise RuntimeError('unexpected browser dependency')
            if not (libs / name).exists():
                shutil.copy(source, libs / name)
    # Use the matching dynamic loader: host and slim base can differ in glibc version.
    loader = 'ld-linux-x86-64.so.2'
    shutil.copy('/lib64/' + loader, libs / loader)
    for file in ('package.json', 'package-lock.json'):
        shutil.copy(Path('apps/web') / file, root)
    subprocess.run(['npm', 'ci', '--ignore-scripts', '--no-audit', '--no-fund'], cwd=root, check=True)
    shutil.move(root / 'node_modules/playwright-core', runtime / 'playwright-core')
    return {str(runtime): '/browser', str(libs / loader): f'/usr/lib/x86_64-linux-gnu/{loader}'}
