#!/usr/bin/python3
"""Use the installed office desktop metadata, preserving its MIME types, actions and icons."""
from pathlib import Path
import configparser
import sys

OFFICE = {
    'libreoffice-writer': ('文字处理', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-calc': ('电子表格', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-impress': ('演示文稿', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'libreoffice-draw': ('绘图', 'SAL_USE_VCLPLUGIN=gtk3 GTK_IM_MODULE=fcitx'),
    'wps-office-wps': ('WPS 文字', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
    'wps-office-et': ('WPS 表格', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
    'wps-office-wpp': ('WPS 演示', 'QT_IM_MODULE=fcitx XMODIFIERS=@im=fcitx'),
}
def configure(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for app, (name, environment) in OFFICE.items():
        entry = source / (app + '.desktop')
        dest = target / entry.name
        if not entry.is_file():
            dest.unlink(missing_ok=True)
            continue
        lines = []
        for line in entry.read_text().splitlines():
            if line.startswith('Exec='):
                line = 'Exec=env ' + environment + ' ' + line[5:]
            if line.startswith('Name[zh_CN]=') and '[Desktop Entry]' in lines and not any(
                    s.startswith('[Desktop Action ') for s in lines):
                continue
            lines.append(line)
            if line == '[Desktop Entry]':
                lines.append('Name[zh_CN]=' + name)
        tmp = dest.with_suffix('.new')
        tmp.write_text('\n'.join(lines) + '\n')
        tmp.replace(dest)

def enable_pinyin(home):
    """Seed the user's normal input group once without resetting any preferences."""
    directory = home / '.config/fcitx5'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = directory / '.xr-office-initialized'
    if marker.exists():
        return
    path = directory / 'profile'
    profile = configparser.ConfigParser(interpolation=None)
    profile.optionxform = str
    profile.read(path)
    if not profile.has_section('Groups/0'):
        profile['Groups/0'] = {'Name': 'Default', 'Default Layout': 'us', 'DefaultIM': 'keyboard-us'}
        profile['Groups/0/Items/0'] = {'Name': 'keyboard-us', 'Layout': ''}
        profile['GroupOrder'] = {'0': 'Default'}
    for group in [k for k in profile if k.startswith('Groups/') and k.count('/') == 1]:
        prefix = group + '/Items/'
        items = [k for k in profile if k.startswith(prefix)]
        if not any(profile[k].get('Name') == 'pinyin' for k in items):
            n = max((int(k[len(prefix):]) for k in items), default=-1) + 1
            profile[prefix + str(n)] = {'Name': 'pinyin', 'Layout': ''}
    tmp = path.with_suffix('.new')
    with tmp.open('w') as stream:
        profile.write(stream, space_around_delimiters=False)
    tmp.replace(path)
    marker.touch(mode=0o600)

if __name__ == '__main__':
    if sys.argv[1:] == ['--input-profile']:
        enable_pinyin(Path.home())
    else:
        configure(Path('/usr/share/applications'), Path('/run/xr-office/applications'))
