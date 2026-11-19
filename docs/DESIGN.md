# Design Document: Character Catalog

| | |
|---|---|
| **Author** | Dariia Voitenko, group KN-31, Optima College |
| **Course** | Object-Oriented Programming, Practicals 13, 14 and 15 |
| **Topic** | Topic 1: Character Catalog |
| **Status** | Implemented |

## 1. Introduction

The project is a console application that keeps a catalog of game characters.
A user can list and search characters, look at one character in detail (including a link
to its artwork), create a character through a dialog, import characters from a JSON file
in the format of the game API, keep character portraits in a local cache, and save the
catalog to disk.

This document describes the structure of the whole application. Three parts are described
in detail:

- the **command line interface** (User Interface category, Practical 13);
- the **business logic** (Core category, Practical 14): parsing of the API data,
  the catalog rules, and the interface that a future graphical UI will use;
- the **data persistence** (Persistence category, Practical 15): how the catalog and the
  portraits are stored, and how the portrait cache reduces requests to the server.

## 2. Goals and Non-Goals

**Goals**

- Parse the JSON that the character API returns into objects of our own model.
- Prepare the data for a graphical interface: searching, filtering, sorting and
  lists of available filter values.
- Show the list of characters and a character card with a link to its graphics.
- Create a character through a dialog and save user data between runs.
- Download character portraits into local files and use them as a cache, so that the server
  is asked for each picture only once.
- Never leave a half-written file: a failure while saving must not destroy existing data.
- Keep the core independent of the console, files and the network, so that the CLI and a
  future GUI can share it.

**Non-goals**

- The graphical interface itself (a later layer, see Rollout Plan).
- Loading character data from the remote server in this version (the server is unavailable,
  see Constraints).
- Automatic cache expiry, multi-user access, or a database.

## 3. Assumptions

- A single user works with the application at a time.
- The catalog is small (tens of characters), so it lives in memory.
- Portraits practically never change on the server, so a cached picture can be kept until
  the user asks for a refresh.
- JSON serialization is enough for persistence (as taught in the course).
- Python 3.9 or newer is installed.

## 4. Constraints and Limitations

- The remote service `genshin.jmp.blue` returned `HTTP 521 (Web server is down)` on
  2026-10-30 and again on 2026-11-11. Its responses could not be inspected, so the parser
  is designed from the fields used in earlier practicals (`name`, `title`, `vision`,
  `weapon`, `nation`) and is deliberately tolerant: unknown fields are ignored and every
  field except `name` is optional. The sample file `samples/characters_api.json` imitates
  the API format and lets the parser be exercised without the network.
- Portraits are served by the same service, so they cannot be downloaded from it while it is
  down. The download and cache code is tested against a real local HTTP server and can be
  demonstrated with one (see section 8.7). The first caching attempt against the real service
  will work as soon as it is back online.
- The catalog ships with a built-in starter set of characters (stubs), which the
  assignment explicitly allows. Image links in it point to the same service.
- Character names are unique (case-insensitive, extra spaces ignored).
- The terminal must support UTF-8 and box-drawing characters.

## 5. Potential Solutions

| Option | Description | Decision |
|---|---|---|
| A | Put all logic into one `main` function with an `if/elif` chain | Rejected: hard to test and to extend |
| B | Layered application: CLI facade, framework-free core, separate persistence | **Chosen** |
| C | Load characters from the remote API on every start | Rejected for now: the server is down; it will reuse the same parser later |

For the parser two shapes were considered: a function that returns raw dictionaries, or a
class that returns validated model objects. The second was chosen because every layer above
then works with `CharacterProfile` only and never with the shape of the server response.

Persistence options are compared separately in section 8.2.

## 6. System Design and Architecture

### 6.1 Layers (N-tier architecture)

```
 Presentation layer          Business logic layer          Persistence layer
 ------------------          --------------------          -----------------
 cli/ (CLI, commands,   -->  core/ (CharacterProfile,      infra/ (CatalogStorage,
 renderers, graphic)         CharacterCatalog,              JsonFileSource,
 [future: GUI]               CharacterApiParser)            ImageCache, HttpImageFetcher,
                                                            write_atomic, display)

 The presentation layer depends on the core, never the other way round.
 The core does not import the interface or the persistence layer (checked by a test).
```

The entry point `catalog_app.py` is the only place where the layers are wired together
(composition root).

### 6.2 Terminology and components

| Component | Layer | Responsibility |
|---|---|---|
| `CLI` | presentation | Facade. Reads lines, hands them to the active command strategy, prints results. |
| `ArgParser`, `Args` | presentation | Splits a raw line into a command name and arguments. |
| `CommandStrategy`, `CatalogStrategy` | presentation | A replaceable set of commands; the catalog commands. |
| `CatalogCommand` and subclasses | presentation | One class per user action. |
| `Renderer` and subclasses | presentation | Turn an object into text for the console. |
| `CLIGraphic` | presentation | Console-specific elements: messages, boxes, tables. |
| `Presenter`, `Displayer` | presentation / infra | Classes from earlier practicals; the only code that touches keyboard and screen. |
| `CharacterProfile` | core | Model of one character; validates its own data. |
| `CharacterCatalog` | core | Collection of profiles: add, merge, find, query, export and import as plain data. |
| `CatalogFilter` | core | Search text, filters and sort order for one query. |
| `CharacterApiParser`, `ParseResult`, `ParseError` | core | Turn API JSON into profiles and report problems. |
| `CatalogStorage` | persistence | Reads and writes the catalog as a JSON file. |
| `JsonFileSource` | persistence | Reads a JSON file and returns the decoded data. |
| `write_atomic` | persistence | Writes a file so that a failure never leaves it half-written. |
| `ImageCache`, `CachedImage`, `CacheStats` | persistence | Disk cache of portraits: lookup, download on a miss, refresh, clear, statistics. |
| `HttpImageFetcher`, `FetchedImage`, `ImageError` | persistence | Downloads one picture over HTTP and validates it; the only code that touches the network. |

### 6.3 Class diagram (presentation layer)

```mermaid
classDiagram
    class CLI {
        +use_strategy(strategy)
        +exec_command(raw)
        +display(obj, renderer)
        +ask(prompt)
        +run()
    }
    class ArgParser {
        +parse_args(raw) Args
    }
    class CommandStrategy {
        <<abstract>>
        +register_command(name, command_class)
        +get_command_selectors()
        +exec_command(cli, args)
        +create_command(command_class, cli, args)*
    }
    class CatalogStrategy
    class CatalogCommand {
        <<abstract>>
        +execute()
    }
    class Renderer {
        <<abstract>>
        +render(obj) str
    }
    class CharacterCatalog
    class CatalogStorage
    class ImageCache

    CLI --> ArgParser
    CLI --> CommandStrategy
    CommandStrategy <|-- CatalogStrategy
    CatalogStrategy ..> CatalogCommand : creates
    CatalogCommand <|-- ListCommand
    CatalogCommand <|-- ShowCommand
    CatalogCommand <|-- SearchCommand
    CatalogCommand <|-- PortraitCommand
    CatalogCommand <|-- PortraitsCommand
    CatalogCommand <|-- CacheCommand
    CatalogCommand <|-- CreateCommand
    CatalogCommand <|-- ImportCommand
    CatalogCommand <|-- UpdateCommand
    CatalogCommand <|-- SaveCommand
    CatalogCommand <|-- HelpCommand
    CatalogCommand <|-- ExitCommand
    CatalogCommand --> CharacterCatalog
    CatalogCommand --> CatalogStorage
    CatalogCommand --> ImageCache
    CatalogCommand ..> Renderer : uses via CLI
    Renderer <|-- ProfileRenderer
    Renderer <|-- ProfileListRenderer
    Renderer <|-- CommandListRenderer
```

### 6.4 Design patterns

| Pattern | Where | Why |
|---|---|---|
| **Facade** | `CLI` | External code uses three methods (`use_strategy`, `exec_command`, `display`). |
| **Strategy** | `CommandStrategy`, `Renderer`, `SORT_KEYS`, the fetcher of `ImageCache` | Command sets, output formats, sort orders and the way pictures are downloaded can be replaced without changing the code that uses them. Tests replace the fetcher with a fake one. |
| **Command** | `CatalogCommand` (reuses `Command` from earlier practicals) | Each user action is an object; adding one does not touch the others. |
| **Template Method** | `CommandStrategy.exec_command` | Fixed order of steps; subclasses only decide how to create a command. |
| **Mapper** | `CharacterApiParser` | Translates the external format into the domain model in one place. |
| **Read-through cache** (an architectural approach, not a GoF pattern) | `ImageCache` | One place decides whether a picture comes from disk or from the network. |

## 7. Business Logic (Core)

### 7.1 Responsibilities

The core answers the question "what does the application do with characters", independently
of how the answer is shown or stored.

| The core does | The core does not |
|---|---|
| Validates and normalizes character data | Print anything or read the keyboard |
| Parses API JSON into `CharacterProfile` objects | Open files or make network requests |
| Keeps names unique, finds characters, merges imported ones | Know how a character card looks on screen |
| Searches, filters and sorts for any interface | Know which interface calls it |

**Dependency rule.** Modules in `core/` import neither `cli` nor `infra`, and `infra` imports
neither `cli` nor `core`. This is enforced by `tests/test_architecture.py`, so the rule
cannot be broken by accident.

### 7.2 Domain model

`CharacterProfile` has six text fields. Validation lives in the model, so an invalid
profile cannot exist anywhere in the program.

| Field | Rule |
|---|---|
| `name` | Required; extra spaces are collapsed; unique within the catalog (case-insensitive) |
| `title`, `vision`, `weapon`, `nation` | Optional; spaces are trimmed |
| `image_url` | Optional; if present it must start with `http://` or `https://` |

### 7.3 Parsing the API data

`CharacterApiParser` is the only class that knows the shape of the server response.

| API field | Profile field | If missing or not text |
|---|---|---|
| `name` | `name` | The item is rejected with an error |
| `title` | `title` | Empty string |
| `vision` | `vision` | Empty string |
| `weapon` | `weapon` | Empty string |
| `nation` | `nation` | Empty string |
| `image_url` (optional) | `image_url` | Used if it is an `http(s)` link; otherwise derived from the name, see the next row |
| (derived from `name`) | `image_url` | `<base>/<id>/card`, where `<id>` is the name in lower case with spaces replaced by hyphens (`Hu Tao` becomes `hu-tao`); empty if the name has no Latin letters or digits |
| any other field | not used | Ignored |

Rules:

- The input may be one JSON object or a list of objects (`parse`), or raw text (`parse_text`).
- Numbers are accepted as text; `null`, lists, objects and booleans become an empty string.
- **One broken item never breaks the rest.** Problems are collected in `ParseResult.errors`
  (`"item 2: no name field"`), valid items go to `ParseResult.profiles`.
- A name repeated inside one response is reported as an error and skipped.
- Only a response that is not JSON, or is neither an object nor a list, raises `ParseError`.

Pseudo code:

```
parse(data):
    items = [data] if data is an object, data if it is a list, otherwise raise ParseError
    for each item:
        try build a profile from the fields above
        except invalid item: remember "item N: reason" and continue
        if the name was already seen: remember an error and continue
    return ParseResult(profiles, errors)
```

Example:

```json
{"name": "Hu Tao", "title": "Fragrance in Thaw", "vision": "Pyro",
 "weapon": "Polearm", "nation": "Liyue", "rarity": 5}
```

becomes `CharacterProfile(name="Hu Tao", title="Fragrance in Thaw", vision="Pyro",
weapon="Polearm", nation="Liyue", image_url="https://genshin.jmp.blue/characters/hu-tao/card")`;
the unknown field `rarity` is ignored.

### 7.4 Catalog rules and queries

```mermaid
classDiagram
    class CharacterApiParser {
        +parse_text(text) ParseResult
        +parse(data) ParseResult
        +parse_character(data) CharacterProfile
    }
    class ParseResult {
        +profiles
        +errors
    }
    class CharacterCatalog {
        +add(profile)
        +merge(profiles)
        +find(name)
        +get_by_number(number)
        +query(filter)
        +values_of(field)
        +all()
    }
    class CatalogFilter {
        +text
        +vision
        +weapon
        +nation
        +sort_by
    }
    class CharacterProfile {
        +name
        +title
        +vision
        +weapon
        +nation
        +image_url
    }
    CharacterApiParser ..> CharacterProfile : creates
    CharacterApiParser --> ParseResult
    CharacterCatalog o-- CharacterProfile
    CharacterCatalog ..> CatalogFilter : query
```

| Operation | Rule |
|---|---|
| `add(profile)` | Rejects a name that already exists |
| `merge(profiles)` | Adds new names, **skips existing ones without overwriting**, returns `(added, skipped)`; marks the catalog as changed only if something was added |
| `query(filter)` | Free text matches name, title, vision, weapon or nation (substring, case-insensitive). `vision`, `weapon`, `nation` filters need an exact value (case-insensitive); an empty value means any. All conditions are combined with AND. |
| sorting | By `name`, `vision`, `weapon` or `nation`; ties are broken by name; an unknown key raises `ValueError`. Sort orders live in the `SORT_KEYS` table, so a new one is one new line. |
| `values_of(field)` | Sorted distinct non-empty values of `vision`, `weapon` or `nation` |
| unsaved changes | `dirty` flag is set by changes and cleared by save, load and update |

### 7.5 Data flow of an import

```mermaid
sequenceDiagram
    participant U as User
    participant I as ImportCommand
    participant S as JsonFileSource
    participant P as CharacterApiParser
    participant K as CharacterCatalog
    U->>I: import samples/characters_api.json
    I->>S: read(path)
    S-->>I: decoded JSON
    I->>P: parse(data)
    P-->>I: ParseResult(profiles, errors)
    I->>K: merge(profiles)
    K-->>I: added, skipped
    I-->>U: report with counts
```

The command only orchestrates: the file is read by the persistence layer, the format is
understood by the parser, the rules are applied by the catalog. When the server becomes available
again, only the first step changes (a web client instead of a file); the parser and the catalog stay the same.

### 7.6 What the graphical interface gets

A GUI needs no new business logic, only a presentation layer on top of these calls:

| GUI element | Core or persistence call |
|---|---|
| Character list (with search box, filters and sort selector) | `catalog.query(CatalogFilter(text=..., vision=..., weapon=..., nation=..., sort_by=...))` |
| Filter drop-down lists | `catalog.values_of("vision")`, `"weapon"`, `"nation"` |
| Open a character | `catalog.find(name)` or `catalog.get_by_number(n)` |
| Show a portrait | `image_cache.get(profile.image_url).path`, a local file that a GUI can load directly |
| Add a character from a form | `CharacterProfile(...)` then `catalog.add(profile)`; invalid data raises `ValueError` with a readable message |
| Load from the server | `CharacterApiParser().parse_text(response_text)` then `catalog.merge(result.profiles)` |

A *ViewModel* for one list row is built on the GUI side from a `CharacterProfile`:
the title text is `name`, the subtitle is `title`, the badges are `vision`, `weapon` and `nation`,
the picture is the local file returned by the cache. The core never depends on it.

### 7.7 Error handling

| Situation | Behaviour |
|---|---|
| Unknown command | Message and a hint to type `help` |
| `show` without or with an unknown name/number | Error message |
| Empty or duplicate name, invalid link in `create` | Error message, catalog unchanged |
| Import file missing, unreadable, not JSON, or not an object/list | Error message, catalog unchanged |
| Import with some broken items | Good items are imported, the count of problems and the first five messages are shown |
| Search with an unknown condition or sort key | Error message listing the allowed ones |
| File cannot be written | Error message; `exit` does not quit if the save requested there failed |
| Data file missing or damaged on `update` | Error message, current catalog is kept |
| Unsaved changes on `update` or `exit` | The user is asked to confirm |
| Input interrupted inside a dialog | Only that command is cancelled |
| Portrait cannot be downloaded or saved | Error message with the reason; nothing is stored (see section 8.5) |

### 7.8 Performance, security, caching

The catalog is tiny and local, so performance is not a concern. Input from files and from
the user is validated before use and is never executed. Network access and caching of pictures
are described in section 8.

## 8. Data Persistence and Caching (Persistence layer)

### 8.1 What is stored and where

Everything that must survive a restart lives in the persistence layer. By default the
files are created in the working directory, next to each other.

| Data | Format | Location | Written | Read |
|---|---|---|---|---|
| Character catalog | JSON text, UTF-8 | `catalog.json` | on `save`, on `exit` if the user agrees, on the first run (starter set) | on start and on `update` |
| Character portraits | binary image files | `portraits/<hash>.<ext>` | on the first request for a picture (`portrait`, `portraits`) | on every later request |
| Starter characters | Python code | `core/catalog.py` | never | on the first run or when the file is damaged |
| Sample data | JSON and PNG | `samples/` | by hand | by the `import` command |

Not persisted: the cache counters (they describe the current run only) and the unsaved-changes flag.

Format of `catalog.json`:

```json
{
    "characters": [
        {
            "name": "Amber",
            "title": "Outrider",
            "vision": "Pyro",
            "weapon": "Bow",
            "nation": "Mondstadt",
            "image_url": "https://genshin.jmp.blue/characters/amber/card"
        }
    ]
}
```

The persistence layer works with plain dictionaries, so it does not depend on core classes.
The core exposes `get_all_data()` and `load_from_data()` (the same names as in `CharacterManager`).

### 8.2 Choice of approach

The material of Practical 15 names two ways to keep data between runs: serialization to files and a database.

| Option | For the catalog | For the portraits |
|---|---|---|
| **JSON file** | **Chosen.** Human-readable, compact, built into Python, the same format as the API, trivial to inspect and back up. | Not suitable: binary data |
| XML file | Rejected: most of the file would be markup | Not suitable |
| YAML file | Rejected: indentation-based syntax and an external library are needed, and it is meant for configuration | Not suitable |
| Relational database | Rejected: tens of records do not justify a database server, a schema and an ORM | Rejected: databases are a poor place for raw image bytes |
| **Plain files in a folder** | Not needed | **Chosen.** Pictures are already files, and the operating system serves them efficiently |

The decision is revisited if the catalog grows to thousands of records or gets several users.

### 8.3 Location of the files

`catalog.json` and `portraits/` are created in the working directory (by default the portraits folder
is next to the catalog file). Both are listed in `.gitignore`, because they are user data and must not
be committed. The paths are passed in from the composition root (`build_cli(presenter, storage_path, ..., images_dir)`),
so changing them needs no other code change.

The same material recommends the special application-data folders of the operating system (`AppData` on Windows,
a dot-folder in the home directory on Linux and macOS) for installed programs. They were not chosen
because this is a course project that runs from its own folder, and the files should be easy to find,
inspect and delete. Moving to such a folder later is a one-line change in the composition root.

### 8.4 Safe writing

Both the catalog and the pictures are written with `write_atomic`:

1. the data is written to a temporary file next to the target (`name.tmp`);
2. the temporary file replaces the target in a single operation (`os.replace`);
3. if anything fails, the temporary file is removed and the previous version of the target is untouched.

So a crash or a full disk never leaves a half-written `catalog.json` or a cut-off picture.

Further protections for the catalog:

- a damaged `catalog.json` is never overwritten: the application warns the user and starts with the starter set;
- the `dirty` flag tracks unsaved changes; `exit` and `update` ask for confirmation, and `exit` does not quit if saving failed;
- an import never overwrites existing characters.

### 8.5 Portrait cache (buffering)

**Purpose.** Reduce the number of requests to the server. Each portrait is downloaded once and then served from disk,
also after the application is restarted.

**Algorithm** (read-through cache, implemented in `ImageCache.get`):

```mermaid
flowchart TD
    A[Request for a picture by its URL] --> B{File for this URL in the cache folder?}
    B -- yes --> C[Return the local path, no network request]
    B -- no --> D[Download through the fetcher]
    D --> E{Valid image?}
    E -- no --> F[Report the error, store nothing]
    E -- yes --> G[Write to a temporary file, then replace atomically]
    G --> H[Return the local path]
```

```mermaid
sequenceDiagram
    participant U as User
    participant C as PortraitCommand
    participant I as ImageCache
    participant F as HttpImageFetcher
    participant D as Disk
    participant S as Server
    U->>C: portrait amber
    C->>I: get(url)
    I->>D: look for the file
    D-->>I: not found
    I->>F: fetch(url)
    F->>S: HTTP GET
    S-->>F: image bytes
    F-->>I: FetchedImage
    I->>D: write atomically
    I-->>C: CachedImage(path, from_cache=False)
    U->>C: portrait amber
    C->>I: get(url)
    I->>D: look for the file
    D-->>I: found
    I-->>C: CachedImage(path, from_cache=True)
```

**File names.** The name is the first 16 hexadecimal characters of the SHA-256 hash of the URL plus an extension chosen
from the `Content-Type` that the server reported (`png`, `jpg`, `gif`, `webp`, `svg`, otherwise `img`).
The same URL always gives the same file, and the name is always safe for the file system, whatever the URL contains.
Only files that match this naming pattern are treated as cache files, so foreign files in the folder are never touched.

**Validation of a download** (in `HttpImageFetcher`):

| Rule | Why |
|---|---|
| Only `http://` and `https://` addresses | A `file://` address must not read local files |
| `Content-Type`, if sent, must start with `image/` | An error page must not be stored as a picture |
| Body must not be empty | An empty answer is useless |
| Body must not exceed 5 MB (`max_bytes`) | A wrong address must not fill the disk |
| Timeout of 5 seconds | The program must not hang on a dead server |

**Invalidation.** There is no automatic expiry, because portraits practically never change.
`portrait <name> --refresh` downloads one picture again, and `cache clear` deletes all cached pictures after confirmation.
A refresh that fails keeps the old file.

**Failures.**

- A failed download is not cached: the next request asks the server again.
- Nothing half-written can appear (see 8.4).
- `portraits` (all characters) counts consecutive failures per server. After three in a row the remaining
  characters of that server are skipped, so the program does not wait for a timeout for each of them.
  Characters on other servers are still processed.

**Statistics.** `cache` shows the folder, the number and size of cached files, and the counters of the current run:
served from the cache, downloaded, failed.

**Layering.** The cache lives entirely in the persistence layer and knows nothing about characters. It receives a URL
and a fetcher. The core never touches the network or the disk. A graphical interface will call
`image_cache.get(url).path` and load the returned local file.

### 8.6 Limitations and trade-offs

- No automatic expiry and no size limit for the cache folder. The folder can be cleared with `cache clear`.
- No locking: if two copies of the program ran at the same time, a picture could be downloaded twice.
  The files stay valid because of the atomic replacement.
- File names are hashes, so they are not readable by a person; the mapping to a character goes through the URL.
- Counters are kept in memory for the current run only.

### 8.7 Demonstration without the real server

The real service is down, so the cache can be shown with a small local server that serves the sample pictures:

```
# terminal 1
cd samples/portraits
python3 -m http.server 8000

# terminal 2, from the project folder
python3 catalog_app.py
import samples/characters_local.json
portraits
portraits
cache
```

The first `portraits` downloads three pictures (the fourth character has no picture on the server, which shows
error handling), the second reports that they are already in the cache, and `cache` shows the counters. The server's own log in
terminal 1 shows that each picture was requested only once. The characters of the starter set point to the real
service and fail while it is down; after three failures in a row their server is skipped.

## 9. Command Line Interface

Start the application: `python3 catalog_app.py`

| Command | Usage | Result |
|---|---|---|
| `list` | `list` | Table of all characters with numbers |
| `show` | `show <name or number>` | Character card with the link to its image |
| `search` | `search <text> [vision=..] [weapon=..] [nation=..] [sort=..]` | Characters that match, without numbers |
| `portrait` | `portrait <name or number> [--refresh]` | Saves one portrait to the local cache (or reports that it is already there) |
| `portraits` | `portraits` | Saves the portraits of all characters to the cache and reports counts |
| `cache` | `cache` or `cache clear` | Shows the state of the cache, or deletes the cached pictures after confirmation |
| `create` | `create` | Dialog asking name, title, vision, weapon, nation, image link |
| `import` | `import <file>` | Adds characters from a JSON file in the API format and reports counts |
| `update` | `update` | Re-reads the catalog from the file and shows the list |
| `save` | `save` | Writes the catalog to the file |
| `help` | `help` | Table of available commands |
| `exit` | `exit` | Quits; offers to save when there are unsaved changes |

Command names are case-insensitive. Messages are prefixed with `[Успіх]` or `[Помилка]`.
Examples: `search pyro`, `search bow nation=liyue sort=name`, `import samples/characters_api.json`, `portrait hu tao`.

**Extending the CLI**

- New command: create a subclass of `CatalogCommand` and register it in `CatalogStrategy`.
- New command set (for example for a text game): subclass `CommandStrategy` and pass it to `cli.use_strategy(...)`.
- New output format: subclass `Renderer` and pass it to `cli.display(...)`.

## 10. API / Endpoints

There are no network endpoints in this version. The public programming interface of the core
is described in section 7.6; the one of the CLI is `CLI.use_strategy(strategy)`,
`CLI.exec_command(raw)` and `CLI.display(obj, renderer)`. The application is a client of the
character service: it requests pictures with `HTTP GET` (section 8.5).

## 11. Rollout Plan

1. **Phase 1 (Practical 13):** console catalog with local JSON storage and starter data.
2. **Phase 2 (Practical 14):** parser for the API format, search, filters, sorting, import from a file.
3. **Phase 3 (Practical 15, this version):** portrait download and disk cache, safe file writing, documented persistence.
4. **Phase 4:** load characters from the remote API: a web client (`WebApiClient` already exists)
   feeds `CharacterApiParser.parse_text`; nothing else changes.
5. **Phase 5:** graphical interface as a second presentation layer on top of the same core and cache.
6. **Phase 6 (optional):** text game as another command set (`CommandStrategy`) and its own business logic.

No data migration is needed: the catalog file has a single top-level key and can be extended, and the cache can be
deleted and rebuilt at any time.

## 12. Test Plan

- Automated tests are written with `pytest` and live in `tests/`.
- The console is replaced by a fake `Presenter` with scripted answers, and the network by a fake fetcher,
  so tests need no keyboard and no internet. Files are created only in temporary folders.
- Covered: model validation; the parser (all fields, defaults, odd types, unknown fields, explicit and derived image links,
  broken items, duplicates, wrong top level, broken JSON); catalog rules (uniqueness, merge policy,
  search, every filter, every sort order, filter values); storage and file source (missing,
  damaged, non-UTF-8 and unwritable files); safe writing (success, replacement failure keeps the old file, no leftovers);
  the portrait cache (miss, hit, restart, every content type, empty and foreign files, failures, refresh, clear, statistics);
  every command including error paths; the dialogs; the exit confirmation; restart persistence;
  application wiring; the sample files; and the dependency rule between layers.
- The downloader is tested against a **real local HTTP server** started inside the test (valid image, HTML page,
  404, empty body, oversized body, missing content type, forbidden address schemes, unreachable server).
- An end-to-end test runs the `portrait` command twice through the whole stack and checks that the server saw
  only one request and that the file on disk equals the picture.
- Manual check: follow section 8.7, then run `python3 catalog_app.py`, `import samples/characters_api.json`,
  `search pyro`, `create`, `save`, `exit`, start again and run `list`.

Run all tests: `python3 -m pytest`

## 13. Appendix

- Lecture 10 (project design) and the lectures on behavioural patterns.
- Practical 13 (command line interface), 14 (business logic) and 15 (data persistence) assignments.
- `samples/characters_api.json`: sample data in the API format.
- `samples/characters_local.json` and `samples/portraits/`: sample characters and pictures for the local cache demonstration.

## 14. Review Sign-Off

| Role | Name | Date |
|---|---|---|
| Reviewer | | |
