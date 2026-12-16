#!/usr/bin/env python3
"""Read the configured plugin directory without starting Pwnagotchi."""
import glob
from pathlib import Path
import sys

try:
    import tomllib as toml_parser
except ImportError:
    # Older Python installations may supply the same parser through tomli/toml.
    try:
        import tomli as toml_parser
    except ImportError:
        try:
            import toml as toml_parser
        except ImportError:
            sys.exit('A TOML parser is required. Use Python 3.11+ or install python3-toml.')


def plugin_dir(config_dir=Path('/etc/pwnagotchi')):
    main = {}

    def read_main(filename):
        if filename.is_file():
            data = toml_parser.loads(filename.read_text(encoding='utf-8'))
            main.update(data.get('main', {}))

    read_main(config_dir / 'default.toml')
    read_main(config_dir / 'config.toml')
    dropins = main.get('confd')
    if dropins:
        for filename in glob.glob(str(Path(dropins) / '*.toml')):
            read_main(Path(filename))

    directory = main.get('custom_plugins')
    if not directory:
        raise ValueError('Cannot detect main.custom_plugins. Set HAT_PLUGIN_DIR to the configured absolute plugin directory.')
    if not isinstance(directory, str) or not directory.startswith('/') or any(
            char in directory for char in ('\0', '\n', '\r')):
        raise ValueError('main.custom_plugins must be an absolute Linux directory path.')
    return directory


if __name__ == '__main__':
    try:
        print(plugin_dir())
    except (OSError, ValueError, TypeError) as error:
        print('Cannot read the Pwnagotchi plugin directory: ' + str(error), file=sys.stderr)
        sys.exit(1)
