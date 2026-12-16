#!/usr/bin/env python3
"""Deployment only. The USB daemon itself has no CLI or control API."""
import argparse
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

SOURCE = Path(__file__).resolve().parent
FILES = {
    'usr/local/bin/pwnagotchihat-usb-daemon': 'pwnagotchihat-usb-daemon',
    'etc/systemd/system/pwnagotchihat-usb.service': 'pwnagotchihat-usb.service',
    'etc/pwnagotchihat-usb.conf': 'pwnagotchihat-usb.conf',
    'etc/udev/rules.d/99-pwnagotchihat-usb.rules': '99-pwnagotchihat-usb.rules',
    'etc/modules-load.d/pwnagotchihat-usb.conf': 'pwnagotchihat-usb.modules',
    'usr/local/share/pwnagotchihat/overlays/pwnagotchihat-role.dtbo': None,
}
SERVICE = 'pwnagotchihat-usb.service'


def checked_paths(root):
    paths = [root / name for name in FILES]
    for path in paths:
        for part in (path, *path.parents):
            if part == root:
                break
            if part.is_symlink():
                raise ValueError('Refusing symlink in deployment path: ' + str(part))
        if path.exists() and not path.is_file():
            raise ValueError('Expected regular deployment file: ' + str(path))
    return paths


def backup_files(root):
    paths = checked_paths(root)
    parent = root/'var/backups'
    parent.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix='pwnagotchihat-usb-setup.', dir=parent))
    for path in paths:
        if path.exists():
            copy = backup / path.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
    return backup


def install_files(source, dtbo, root=Path('/'), config_source=None):
    paths = checked_paths(root)
    sources = {}
    for relative, name in FILES.items():
        candidate = dtbo if name is None else source/name
        if relative == 'etc/pwnagotchihat-usb.conf' and config_source:
            candidate = config_source
        if not candidate.is_file():
            raise FileNotFoundError(candidate)
        sources[relative] = candidate
    backup = backup_files(root)
    for path in paths:
        relative = str(path.relative_to(root)).replace('\\', '/')
        if relative == 'etc/pwnagotchihat-usb.conf' and path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(sources[relative], path)
        path.chmod(0o755 if relative.startswith('usr/local/bin/') else 0o644)
    return backup


def remove_files(root=Path('/'), backup=None):
    paths = checked_paths(root)
    backup = backup if backup is not None else backup_files(root)
    for path in paths:
        path.unlink(missing_ok=True)
    return backup


def run(*args, check=True, timeout=30):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError('%s: %s' % (' '.join(args), result.stderr.strip()))
    return result


def load_daemon():
    loader = importlib.machinery.SourceFileLoader('usb_setup_daemon', str(SOURCE/'pwnagotchihat-usb-daemon'))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


def dependencies():
    for tool in ('systemctl', 'systemd-analyze', 'modprobe', 'dtc', 'dtoverlay', 'ip', 'udevadm'):
        if not shutil.which(tool):
            raise RuntimeError('Missing %s; see USB-USER-GUIDE-CN.md prerequisites' % tool)
    if not (importlib.util.find_spec('smbus2') or importlib.util.find_spec('smbus')):
        raise RuntimeError('Install python3-smbus2 or python3-smbus first')
    for name in ('i2c-dev', 'dwc2', 'libcomposite'):
        run('modprobe', name)
    run('systemctl', 'start', 'sys-kernel-config.mount')


def check_ownership(module):
    module.discover_controller()
    for operation in ('is-active', 'is-enabled'):
        if run('systemctl', operation, '--quiet', 'rpi-usb-gadget-ics.service', check=False).returncode == 0:
            raise RuntimeError('rpi-usb-gadget-ics conflicts; disable/stop it through COM3 first')
    for name in ('g_ether', 'g_multi', 'g_cdc', 'g_serial'):
        if (Path('/sys/module')/name).exists():
            raise RuntimeError('Legacy gadget %s is loaded; unload through COM3 first' % name)
    for gadget in Path('/sys/kernel/config/usb_gadget').iterdir():
        if gadget.name != module.GADGET:
            raise RuntimeError('Unknown gadget; no automatic deletion: ' + str(gadget))
    overlays = module.parse_overlays(run('dtoverlay', '-l').stdout)
    if 'dwc2' in overlays.values():
        raise RuntimeError('Unowned runtime dwc2 overlay; migrate through COM3 first')
    if list(overlays.values()).count(module.OVERLAY) > 1:
        raise RuntimeError('More than one owned role overlay')


def return_to_hub(bus, seconds=24):
    """Wait out any switch, request Hub if needed, and observe autonomous completion."""
    end = time.monotonic() + seconds
    requested = False
    while time.monotonic() < end:
        current = bus.read()
        if current.protocol != 3:
            raise RuntimeError('Autonomous protocol3 APP firmware is required; deployment files retained')
        if (current.state, current.actual, current.target) == (5, 0, 0):
            return current
        if current.state in (0, 5) and not requested:
            # Ordinary absolute target command. There is no daemon handshake.
            bus.bus.write_byte_data(0x50, 0x12, 0)
            requested = True
        time.sleep(.05)
    raise RuntimeError('MCU did not complete autonomous Hub switching; deployment files retained')


def remove_runtime(module, cfg):
    usb = module.LinuxUSB(cfg)
    usb._preflight()
    usb.deadline = time.monotonic() + 20
    # Release the RNDIS netdev BEFORE unbinding its DWC2 parent.
    usb._destroy_function()
    if usb.gadget.exists():
        for child in ('configs/c.1', 'strings/0x409'):
            path = usb.gadget/child
            if path.exists():
                usb._run(['rmdir', str(path)])
        usb._run(['rmdir', str(usb.gadget)])
    owned = [(index, name) for index, name in usb._overlays().items() if name == module.OVERLAY]
    if owned:
        usb._write(usb.driver/'unbind', usb.controller.name)
        usb._run(['dtoverlay', '-r', str(owned[0][0])])
        if not (usb.controller/'driver').exists():
            usb._write(usb.driver/'bind', usb.controller.name)
    if usb.gadget.exists() or module.OVERLAY in usb._overlays().values():
        raise RuntimeError('Owned gadget/overlay survived cleanup')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--remove', action='store_true', help='Back up and remove USB deployment; USB SSH disconnects')
    parser.add_argument('--config', type=Path, help='Initial config only; existing /etc config is preserved')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('Run with sudo bash install-usb-daemon.sh')
    import fcntl
    with open('/run/lock/pwnagotchihat-usb-setup.lock', 'w') as setup_lock:
        fcntl.flock(setup_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        checked_paths(Path('/'))
        dependencies()
        module = load_daemon()
        check_ownership(module)
        config = Path('/etc/pwnagotchihat-usb.conf')
        if args.remove:
            print('Removing USB deployment; USB SSH will disconnect. Use COM3.', flush=True)
            runtime = (Path('/sys/kernel/config/usb_gadget')/module.GADGET).exists()
            runtime |= module.OVERLAY in module.parse_overlays(run('dtoverlay', '-l').stdout).values()
            cfg = module.Config.load(config) if runtime else None
            if cfg:
                module.LinuxUSB(cfg)._preflight()
            backup = backup_files(Path('/'))
            print('Recovery backup: ' + str(backup), flush=True)
            if Path('/etc/systemd/system', SERVICE).exists():
                run('systemctl', 'disable', '--now', SERVICE)
            with open('/run/lock/pwnagotchihat-usb.lock', 'a') as daemon_lock:
                fcntl.flock(daemon_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                # The old daemon could have created resources after the first
                # observation. Re-read only once it has stopped and lock is held.
                runtime = (Path('/sys/kernel/config/usb_gadget')/module.GADGET).exists()
                runtime |= module.OVERLAY in module.parse_overlays(run('dtoverlay', '-l').stdout).values()
                cfg = module.Config.load(config) if runtime else None
                if cfg:
                    module.LinuxUSB(cfg)._preflight()
                bus = module.MCUBus()
                try:
                    return_to_hub(bus)
                    if cfg:
                        remove_runtime(module, cfg)
                finally:
                    bus.close()
                remove_files(backup=backup)
            run('systemctl', 'daemon-reload')
            run('systemctl', 'reset-failed', SERVICE, check=False)
            run('udevadm', 'control', '--reload-rules')
            print('REMOVED: daemon/unit/config/module-rule/udev-rule/role-overlay/gadget/IP')
            print('Kept: source, backup, MCU, UART/I2C/DWC2 boot prerequisites, business services')
            return
        initial = config if config.exists() else (args.config or SOURCE/'pwnagotchihat-usb.conf')
        cfg = module.Config.load(initial)
        if cfg.overlay_dir != '/usr/local/share/pwnagotchihat/overlays':
            raise RuntimeError('Installer requires packaged overlay_dir')
        bus = module.MCUBus()
        try:
            state = bus.read()
        finally:
            bus.close()
        with tempfile.TemporaryDirectory(prefix='pwnagotchihat-usb-build.') as build:
            dtbo = Path(build)/'pwnagotchihat-role.dtbo'
            run('dtc', '-@', '-I', 'dts', '-O', 'dtb', '-o', str(dtbo), str(SOURCE/'pwnagotchihat-role.dts'))
            compile((SOURCE/'pwnagotchihat-usb-daemon').read_text(), 'usb-daemon', 'exec')
            for name in FILES.values():
                if name and not (SOURCE/name).is_file():
                    raise FileNotFoundError(SOURCE/name)
            if args.config and not args.config.is_file():
                raise FileNotFoundError(args.config)
            if Path('/etc/systemd/system', SERVICE).exists():
                run('systemctl', 'stop', SERVICE)
            backup = install_files(SOURCE, dtbo, config_source=args.config)
        print('Recovery backup: ' + str(backup), flush=True)
        run('udevadm', 'control', '--reload-rules')
        if Path('/sys/class/net/usb0').exists():
            run('udevadm', 'trigger', '--action=change', '/sys/class/net/usb0')
            run('udevadm', 'settle', '--timeout=5')
        run('systemctl', 'daemon-reload')
        run('systemd-analyze', 'verify', '/etc/systemd/system/' + SERVICE)
        run('systemctl', 'enable', '--now', SERVICE)
        time.sleep(4)
        run('systemctl', 'is-active', '--quiet', SERVICE)
        print('INSTALLED: service enabled and active; MCU protocol=%d' % state.protocol)
        print('MCU phase=%d (pre-start snapshot); physical switching does not wait for Linux.' % state.state)
        print('Verify: sudo journalctl -u pwnagotchihat-usb -n 20 --no-pager')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('SETUP STOPPED: ' + str(error), file=sys.stderr)
        sys.exit(1)
