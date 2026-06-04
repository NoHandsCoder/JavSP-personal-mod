# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_all

block_cipher = None
curl_datas, curl_binaries, curl_hiddenimports = collect_all('curl_cffi')

project_root = os.path.abspath(os.path.join(SPECPATH, ".."))
python_root = sys.base_prefix
tk_vendor_root = os.path.abspath(os.path.join(SPECPATH, "../vendor/tk-from-original"))
tk_binaries = [
    (os.path.join(python_root, "DLLs", "_tkinter.pyd"), "."),
    (os.path.join(tk_vendor_root, "tcl86t.dll"), "."),
    (os.path.join(tk_vendor_root, "tk86t.dll"), "."),
]
tk_datas = [
    (os.path.join(python_root, "Lib", "tkinter"), "tkinter"),
    (os.path.join(tk_vendor_root, "_tcl_data"), "_tcl_data"),
    (os.path.join(tk_vendor_root, "_tk_data"), "_tk_data"),
]

# generate crawlers list (exlcude list is not needed here)
all_crawlers = []
for file in os.listdir(os.path.join(project_root, 'web')):
    name, ext = os.path.splitext(file)
    if ext == '.py':
        all_crawlers.append('web.' + name)

# workaround for a bug of PyInstaller since 5.0: https://github.com/pyinstaller/pyinstaller/issues/6759
ico_file = os.path.abspath(os.path.join(SPECPATH, "../image/JavSP.ico"))

# pyinstaller locates path relative to the .spec file
a = Analysis([os.path.join(project_root, 'JavSP.py')],
             pathex=[os.path.join(project_root, 'build')],
             binaries=curl_binaries + tk_binaries,
             datas=[
                 (os.path.join(project_root, "core/config.ini"), "."),
                 (os.path.join(project_root, "data/*.*"), "data"),
                 (os.path.join(project_root, "image/sub_mark.png"), "image"),
                 (ico_file, "image")
             ] + curl_datas + tk_datas,
             hiddenimports=all_crawlers + curl_hiddenimports + ['tkinter', 'tkinter.filedialog', '_tkinter'],
             hookspath=[],
             runtime_hooks=[os.path.join(project_root, 'ver_hook.py'), os.path.join(project_root, 'make/tk_hook.py')],
             excludes=[],
             win_no_prefer_redirects=False,
             win_private_assemblies=False,
             cipher=block_cipher,
             noarchive=False)
pyz = PYZ(a.pure, a.zipped_data,
             cipher=block_cipher)
exe = EXE(pyz,
          a.scripts,
          a.binaries,
          a.zipfiles,
          a.datas,
          [],
          name='JavSP',
          debug=False,
          bootloader_ignore_signals=False,
          strip=False,
          upx=True,
          upx_exclude=[],
          runtime_tmpdir=None,
          console=True,
          icon=ico_file)
