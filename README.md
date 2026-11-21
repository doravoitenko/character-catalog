# Character Catalog

A console application for keeping a catalog of game characters, built as a learning
project for an Object-Oriented Programming course.

## Features

- `list`: show all characters
- `show <name or number>`: show a character card with a link to its image
- `search <text> [vision=..] [weapon=..] [nation=..] [sort=..]`: search, filter and sort
- `import <file>`: add characters from a JSON file in the API format (see `samples/`)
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

## Project structure

```
catalog_app.py          entry point of the console catalog
gui_app.py              entry point of the graphical interface (needs PyQt6)
main.py                 menu application from earlier practicals
cli/                    presentation layer: CLI facade, commands, renderers
gui/                    presentation layer: view model and PyQt6 window
core/                   business logic: CharacterProfile, CharacterCatalog, CharacterApiParser and earlier models
infra/                  persistence: JSON files, portrait cache, safe writing, console output
tests/                  automated tests
samples/                sample data in the API format, demo characters and pictures
docs/DESIGN.md          design document
```

## Documentation

See the [design document](docs/DESIGN.md) for architecture, class diagram and the
description of the command line interface.

## Note about the remote API

Earlier practicals loaded characters from `genshin.jmp.blue`. The service was
unavailable (HTTP 521) when this project was finished, so the catalog uses local data.
