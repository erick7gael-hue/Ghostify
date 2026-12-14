"""Builds dist/Ghostify.exe with PyInstaller. Run on Windows: python build.py"""
import importlib.util
import PyInstaller.__main__

# pymobiledevice3 and the packages it loads at runtime (only those installed are bundled)
PACKAGES = ["pymobiledevice3", "pytun_pmd3", "developer_disk_image", "ipsw_parser", "pyimg4",
            "pygnuutils", "construct", "qh3", "srptools", "opack", "opack2", "bpylist2",
            "inquirer3", "pykdebugparser", "hyperframe", "hexdump", "ifaddr", "zeroconf"]

args = ["src/ghostify.py", "--name", "Ghostify", "--onefile", "--noconsole", "--uac-admin",
        "--icon", "assets/ghostify.ico", "--add-data", "assets/ghostify.ico;.", "--noconfirm", "--clean"]
for pkg in PACKAGES:
    if importlib.util.find_spec(pkg):
        args += ["--collect-all", pkg]

PyInstaller.__main__.run(args)
