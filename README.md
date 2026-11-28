# Character Catalog

A console application for keeping a catalog of game characters, built as a learning
project for an Object-Oriented Programming course.

## Features

- `list`: show all characters
- `show <name or number>`: show a character card with a link to its image
- `search <text> [vision=..] [weapon=..] [nation=..] [sort=..]`: search, filter and sort
- `import <file>`: add characters from a JSON file in the API format (see `samples/`)
- `sync [server address]`: load the characters from the character service and add the new ones
- `portrait <name or number> [--refresh]`: save a character portrait to the local cache
- `portraits`: save the portraits of all characters to the cache
- `cache` / `cache clear`: show or clear the portrait cache
- `create`: add a character through a dialog
- `update`: reload the catalog from the file
- `save`: write the catalog to `catalog.json`
- `help`, `exit`

## Requirements

Python 3.9 or newer. Tests need `pytest`; the graphical interface needs `PyQt6`.

## Run

```bash
python3 catalog_app.py
```

On the first run `catalog.json` is created with a starter set of characters.

## Tests

```bash
pip install -r requirements.txt
python3 -m pytest
```

Try it with the sample data:

```
import samples/characters_api.json
search pyro
search weapon=polearm sort=nation
```

## Graphical interface

A desktop window with scrollable character cards (portrait, name, short information), search, filters and sorting.
It uses the same catalog file and portrait cache as the console version.

```bash
python3 -m pip install PyQt6
python3 gui_app.py
```

To see real portraits without the character service, start the local picture server from the section below,
then in the window click **Імпорт…**, choose `samples/characters_local.json` and click **Завантажити портрети**.

## Portrait cache

Portraits are downloaded once and stored in the `portraits/` folder next to `catalog.json`;
later requests are served from disk. The real character service may be unavailable, so the cache can be
tried with a small local server that serves the sample pictures:

```bash
# terminal 1
cd samples/portraits
python3 -m http.server 8000
```

```
# terminal 2, from the project folder
python3 catalog_app.py
import samples/characters_local.json
portraits
portraits
cache
```

The second `portraits` reports that every picture is already in the cache. Details are in the
[design document](docs/DESIGN.md), section 8.

## Try the server synchronization without the real service

The real character service may be unavailable, so the repository contains an imitation of it. It serves the nine sample characters and
a picture for each of them.

```bash
# terminal 1
python3 tools/fake_api.py
```

```
# terminal 2
python3 catalog_app.py
sync http://localhost:8001
portraits
```

In the window press **З сервера…**, enter `http://localhost:8001` and then **Завантажити портрети**. `sync` without an address uses the real
service (`https://genshin.jmp.blue`). Details are in the [design document](docs/DESIGN.md), section 7.9.

## Install on macOS (no Python needed)

1. Download `CharacterCatalog-<version>-mac-<arch>.dmg` from the **Releases** page of this repository
   (`arm64` is for Macs with an Apple chip, `x86_64` for Intel Macs).
2. Open the image and drag **Character Catalog** onto **Applications**.
3. First launch: the application is not signed with a paid Apple certificate, so right-click it, choose **Open**
   and confirm. If macOS says it is damaged, run
   `xattr -dr com.apple.quarantine "/Applications/Character Catalog.app"` once.
4. Your catalog and portraits are kept in `~/Library/Application Support/CharacterCatalog`, so they survive updates.

The console version is in `catalog-cli-<version>-mac-<arch>.zip`: unzip it and run `./catalog-cli`
(for a file downloaded from the internet run `xattr -d com.apple.quarantine catalog-cli` first).
`./catalog-cli --version` prints the version, and `./catalog-cli my.json` uses another catalog file.

## Build the application (for maintainers)

You need a Mac and Python 3.9 or newer.

```bash
python3 -m pip install -r requirements.txt -r requirements-build.txt
bash packaging/build_mac.sh
```

The script runs the tests, builds the application and the console tool with PyInstaller, smoke-tests both, and creates
the DMG, the ZIP archives and `SHA256SUMS.txt` in `dist/`. A build runs on the kind of Mac it was built on.
Details are in the [design document](docs/DESIGN.md), section 10.

## Project structure

```
catalog_app.py          entry point of the console catalog
app_info.py             application name and version
gui_app.py              entry point of the graphical interface (needs PyQt6)
main.py                 old menu application from the first practicals (items 7 to 10 need the character service)
cli/                    presentation layer: CLI facade, commands, renderers
gui/                    presentation layer: view model and PyQt6 window
core/                   business logic: CharacterProfile, CharacterCatalog, CharacterApiParser and earlier models
infra/                  persistence: JSON files, portrait cache, server requests, safe writing, console output
services/               use cases shared by both interfaces (synchronization with the server)
tools/                  imitation of the character service for demonstrations
tests/                  automated tests
samples/                sample data in the API format, demo characters and pictures
docs/DESIGN.md          design document
packaging/              build script and installation text for the macOS release
```

## Documentation

See the [design document](docs/DESIGN.md) for architecture, class diagram and the
description of the command line interface.

## Note about the remote API

Earlier practicals loaded characters from `genshin.jmp.blue`. The service was
unavailable (HTTP 521) when this project was finished, so the catalog uses local data.
