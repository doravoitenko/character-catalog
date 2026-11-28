# Design Document: Character Catalog

| | |
|---|---|
| **Author** | Dariia Voitenko, group KN-31, Optima College |
| **Course** | Object-Oriented Programming, Practicals 13 to 18 |
| **Topic** | Topic 1: Character Catalog |
| **Status** | Final version 1.1.0 |

## 1. Introduction

The project is a console application that keeps a catalog of game characters.
A user can list and search characters, look at one character in detail (including a link
to its artwork), create a character through a dialog, import characters from a JSON file
in the format of the game API or load them from the character server, keep character portraits in a local cache, and save the
catalog to disk.

This document describes the structure of the whole application. Five parts are described
in detail:

- the **command line interface** (User Interface category, Practical 13);
- the **business logic** (Core category, Practical 14): parsing of the API data,
  the catalog rules, and the interface that a future graphical UI will use;
- the **data persistence** (Persistence category, Practical 15): how the catalog and the
  portraits are stored, and how the portrait cache reduces requests to the server;
- the **graphical user interface** (User Interface category, Practical 16): a desktop window with
  scrollable character cards, built with PyQt6 on top of the same core;
- the **deployment** (Practical 17): how the application is packaged into an installable macOS
  application and delivered to users.

## 2. Goals and Non-Goals

**Goals**

- Parse the JSON that the character API returns into objects of our own model.
- Prepare the data for a graphical interface: searching, filtering, sorting and
  lists of available filter values.
- Show the list of characters and a character card with a link to its graphics.
- Create a character through a dialog and save user data between runs.
- Refresh the list of characters from the server (`sync`) and show their portraits through the same cache.
- Download character portraits into local files and use them as a cache, so that the server
  is asked for each picture only once.
- Never leave a half-written file: a failure while saving must not destroy existing data.
- Show the catalog in a desktop window as scrollable cards (portrait, name, short information) with search,
  filters and sorting, and let the user import, add and save characters there.
- Let users install and start the application without Python and without a terminal, and keep
  their data when the application is updated or removed.
- Keep the core independent of the console, files and the network, so that the CLI and the
  GUI share it.

**Non-goals**

- A web or mobile interface, and a graphical interface for the text game.
- Checking the synchronization against the real character service while it is unavailable (see Constraints).
- Automatic cache expiry, multi-user access, or a database.
- Code signing and notarization, installers for Windows and Linux, automatic updates (see section 10.9).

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
- The synchronization (`sync`) uses the endpoints of the real service (`/characters` and `/characters/<id>`), but it could only be
  tested against an imitation of it (`tools/fake_api.py`), because the real service is down. If the real answers differ from the sample
  format, only the parser (`core/api_parser.py`) needs a change.
- The window needs the third-party library PyQt6 (`python3 -m pip install PyQt6`); the console version needs
  nothing but Python. While the real service is down, a character whose portrait was never cached is drawn
  with a grey placeholder instead of a picture.
- The delivered builds are for macOS only and are not signed with a paid developer certificate (section 10.9).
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
 gui/ (view model,           CharacterApiParser)            ImageCache, HttpImageFetcher,
 window)                                                    write_atomic, display)

 The presentation layer depends on the core, never the other way round.
 The core does not import the interface or the persistence layer (checked by a test).
```

The entry point `catalog_app.py` is the only place where the layers are wired together
(composition root). Use cases that both interfaces share (for example the synchronization with the server) live in
`services/`: they combine the core and the persistence layer and know nothing about the interfaces.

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
| `download_all`, `BatchResult` | persistence | Batch download of portraits with the per-server give-up rule; shared by the CLI and the GUI. |
| `CatalogViewModel`, `CardViewModel` | presentation (GUI) | State of the window (search, filters, sort, status) and the user actions; prepares ready-to-show card data and notifies the window. Imports no GUI toolkit. |
| `MainWindow`, `AddCharacterDialog` | presentation (GUI) | PyQt6 view: draws the cards, passes events to the view model. |
| `sync_catalog`, `SyncReport` | services | The use case "refresh from the server": fetch, parse, merge. Shared by the CLI and the GUI. |
| `fetch_all_characters`, `FetchResult`, `ApiError` | persistence | Asks the server for the list of ids and then for every character; gives up on a server that stops answering. |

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
    CatalogCommand <|-- SyncCommand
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
| **MVVM** | `CatalogViewModel` and `MainWindow` | The window only displays what the view model prepares, so all screen logic is testable without a screen. |
| **Observer** | `CatalogViewModel.subscribe` | The view model notifies the window after every change; the window does not poll it. |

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

**Dependency rule.** Modules in `core/` import none of `cli`, `gui`, `infra` and `services`. Modules in `infra/` import none of `cli`,
`gui`, `core` and `services`. Modules in `services/` import neither interface. This is enforced by
`tests/test_architecture.py`, so the rule cannot be broken by accident.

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

A GUI needs no new business logic, only a presentation layer on top of these calls (this is exactly how the window in section 9 is built):

| GUI element | Core or persistence call |
|---|---|
| Character list (with search box, filters and sort selector) | `catalog.query(CatalogFilter(text=..., vision=..., weapon=..., nation=..., sort_by=...))` |
| Filter drop-down lists | `catalog.values_of("vision")`, `"weapon"`, `"nation"` |
| Open a character | `catalog.find(name)` or `catalog.get_by_number(n)` |
| Show a portrait | `image_cache.find(profile.image_url)`, the local file if it is cached (never touches the network); `download_all` fills the cache on request |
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

### 7.9 Synchronization with the server

The command `sync` (and the window button "З сервера…") refreshes the catalog from the character service: it asks the server which
characters exist, fetches each of them and adds the new ones. The work is split between the layers, and each layer does only its part:

| Layer | Part |
|---|---|
| Persistence (`infra/api_sync.py`) | Network only: the list of ids and one request per character; returns the raw answers |
| Core (`CharacterApiParser`, `CharacterCatalog.merge`) | Turns the answers into `CharacterProfile` objects and adds the new ones (the same code as for the import from a file) |
| Services (`services/sync.py`) | Joins the two steps into one use case and returns a `SyncReport`; used by both interfaces |
| Interfaces | Ask for the address, show the counts and the problems |

```mermaid
sequenceDiagram
    participant U as User
    participant S as SyncCommand or view model
    participant Y as sync_catalog
    participant F as fetch_all_characters
    participant A as Server
    participant P as CharacterApiParser
    participant K as CharacterCatalog
    U->>S: sync with a server address
    S->>Y: sync_catalog(catalog, address)
    Y->>F: fetch_all_characters(client)
    F->>A: GET /characters
    A-->>F: list of ids
    loop for every id
        F->>A: GET /characters/id
        A-->>F: JSON of one character
    end
    F-->>Y: answers and errors
    Y->>P: parse(answers)
    P-->>Y: profiles and parse errors
    Y->>K: merge(profiles)
    K-->>Y: added and skipped
    Y-->>S: SyncReport
    S-->>U: counts and problems
```

| Step | Rule |
|---|---|
| Address | Must start with `http://` or `https://`; spaces and a trailing slash are removed. The default is the real service. |
| List of ids | If the server does not answer, or the answer is not a list of strings, nothing is changed and an error is shown. |
| Each character | One request per id (the id is percent-encoded so that it cannot change the path). One failed request does not stop the others. |
| Give-up rule | After three failures in a row the synchronization stops, because the server has probably stopped answering. The characters already received are still added. |
| Parsing | The same `CharacterApiParser` as for the import. Image links are built from the address that was asked: `<address>/characters/<id>/card`. |
| Merge | New names are added, existing ones stay unchanged (section 7.4). The catalog becomes "changed"; saving is the decision of the user. |
| Report | How many characters the server announced, how many were added, how many were already there, the problems (the first five are shown). |

Demonstration without the real service, using the imitation in `tools/fake_api.py` (it serves the nine sample characters and a
different picture for each of them):

```
# terminal 1
python3 tools/fake_api.py

# terminal 2
python3 catalog_app.py
sync http://localhost:8001
portraits
```

In the window press **З сервера…**, enter `http://localhost:8001`, then press **Завантажити портрети**. The log of the imitation shows
that every picture was requested only once, also when the portraits are requested again.

Limitations: the requests are made one after another, so a service with about a hundred characters needs a noticeable time (the window
shows a wait cursor); there is no paging and no authentication; the real service could not be tried (see section 4).

## 8. Data Persistence and Caching (Persistence layer)

### 8.1 What is stored and where

Everything that must survive a restart lives in the persistence layer. By default the
files are created in the working directory, next to each other. The installed application uses the
user data folder of the operating system instead (section 10.5).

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

The same material recommends the special application-data folders of the operating system for installed programs.
They are used by the **installed application** (section 10.5): a program started by a double click has no usable
working directory, so it keeps its data in the standard folder of the user. Runs from the source code keep the files
in the working directory, which makes them easy to find, inspect and delete while developing.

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
and a fetcher. The core never touches the network or the disk. The window draws portraits
with `image_cache.find(url)` (cached files only, never the network) and downloads with `download_all` only when the user
presses the button.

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

## 9. Graphical User Interface (Presentation layer, second interface)

### 9.1 Choice of technology

The assignment asks for a native window application. Options for Python:

| Option | Verdict |
|---|---|
| **PyQt6** | **Chosen.** Named in the assignment, a real native window on every operating system, easy composite widgets (cards), reads PNG, JPEG and WebP, scroll areas included. Installed with one command. |
| Tkinter | Rejected: ships with Python, but the Python 3.9 that comes with Xcode on macOS has the old Tk 8.5, which cannot read PNG pictures and is unreliable. |
| Web page (HTML and a local server) | Rejected: allowed by the assignment as an alternative, but it needs a separate Web API layer and is not a window application. |

The interface is optional: the console version keeps working without PyQt6.

### 9.2 Window structure

A GUI is a tree of widgets, and every element is a window of its own. The window of this application:

```
MainWindow
└── central widget (vertical layout)
    ├── toolbar row
    │   ├── QLineEdit    search box
    │   ├── QComboBox    filter "vision"
    │   ├── QComboBox    filter "weapon"
    │   ├── QComboBox    filter "nation"
    │   └── QComboBox    sort order
    ├── QScrollArea      scrollable list
    │   └── container widget
    │       ├── QLabel   "nothing found" message (hidden while there are cards)
    │       └── QFrame   one card per character (repeated)
    │           ├── QLabel   portrait (picture or grey placeholder)
    │           └── text column: QLabel name, QLabel title, QLabel "vision · weapon · nation"
    ├── button row: QPushButton x 6
    └── QStatusBar       message on the left, "Shown N of M" on the right

AddCharacterDialog (QDialog)
├── QFormLayout with six QLineEdit
└── QDialogButtonBox (OK, Cancel)
```

The basic elements from the lecture are all present: text labels (name, title, counters), text boxes (search, form fields),
buttons, and pictures (portraits).

### 9.3 MVVM: how the window is connected to the data

| Role | Class | Responsibility |
|---|---|---|
| Model | `CharacterCatalog`, `CharacterProfile`, `ImageCache` | The data and its rules (core and persistence layers). Unchanged. |
| ViewModel | `CatalogViewModel`, `CardViewModel` | Holds the state of the screen (search text, filters, sort order, status message) and performs the user actions. Produces ready-to-show cards. |
| View | `MainWindow`, `AddCharacterDialog` | Draws what the view model gives and forwards the events of the user. Contains no rules. |

```mermaid
classDiagram
    class MainWindow {
        +refresh()
        +download_portraits()
        +import_file()
        +sync_from_server()
        +add_character()
        +reload()
    }
    class AddCharacterDialog {
        +values()
    }
    class CatalogViewModel {
        +cards()
        +summary
        +set_search(text)
        +set_filter(field, value)
        +set_sort(key)
        +download_portraits()
        +import_file(path)
        +sync(url)
        +add_character(values)
        +save()
        +reload()
        +subscribe(listener)
    }
    class CardViewModel {
        +name
        +subtitle
        +badges
        +portrait_path
    }
    MainWindow --> CatalogViewModel : binds to
    MainWindow ..> AddCharacterDialog : opens
    CatalogViewModel ..> CardViewModel : creates
    CatalogViewModel --> CharacterCatalog
    CatalogViewModel --> ImageCache
```

The binding is done with the Observer pattern: the window calls `subscribe(self.refresh)` once, and the view model calls
all subscribers after every change of its state. The view model imports no GUI toolkit (a test enforces this), so
all screen logic can be tested without a screen. Only `gui/window.py` imports PyQt6 (also enforced by a test).

```mermaid
sequenceDiagram
    participant U as User
    participant W as MainWindow
    participant V as CatalogViewModel
    participant K as CharacterCatalog
    participant I as ImageCache
    U->>W: types amb in the search box
    W->>V: set_search
    V-->>W: notify, window calls refresh
    W->>V: cards
    V->>K: query with the current filter
    K-->>V: matching profiles
    V->>I: find the cached file for each profile
    I-->>V: local file or nothing
    V-->>W: list of CardViewModel
    W->>W: rebuild the card widgets
```

### 9.4 Event handling

The window follows the event-driven model: a method is subscribed to each widget event.

| Event | Handler | View model call | Result |
|---|---|---|---|
| Text changed in the search box | connected directly | `set_search(text)` | Cards are filtered |
| Selection changed in a filter drop-down | `_on_filter_changed` | `set_filter(field, value)` | Cards are filtered |
| Selection changed in the sort drop-down | `_on_sort_changed` | `set_sort(key)` | Cards are reordered |
| Click "Завантажити портрети" | `download_portraits` | `download_portraits()` | Portraits are downloaded into the cache, cards show them |
| Click "Імпорт…" | `import_file` (file dialog) | `import_file(path)` | Characters are added; counts shown in the status bar |
| Click "З сервера…" | `sync_from_server` (asks for the server address) | `sync(url)` | Characters are fetched from the server; counts shown in the status bar |
| Click "Додати персонажа…" | `add_character` (form dialog) | `add_character(values)` | On invalid data the reason is shown and the form stays open |
| Click "Оновити з файлу" | `reload` (asks first if there are unsaved changes) | `reload()` | The catalog is re-read from the file |
| Click "Зберегти" | connected directly | `save()` | The catalog is written to the file |
| Closing the window | `closeEvent` | `has_unsaved_changes`, `save()` | Asks Save, Discard or Cancel when there are unsaved changes |

The text on the screen is in Ukrainian, like in the console version.

### 9.5 Behaviour and decisions

- **Drawing never uses the network.** A card gets its portrait only from the cache (`ImageCache.find`). Pictures are downloaded
  only when the user presses the button, so the window opens instantly even when the server is down.
- **Placeholder.** A character without a cached portrait gets a grey tile with a text instead of a picture.
- **Filter lists follow the data.** Drop-downs are rebuilt when the catalog changes (import, add, reload). If the chosen filter value
  no longer exists, the filter is reset so that the list does not look empty without a reason.
- **Shared data.** The window and the console use the same `catalog.json` and the same `portraits` folder, so a character created in one
  is visible in the other after saving.
- **Protection from losing work.** The window asks before closing or reloading when there are unsaved changes.
- **Reuse.** Parsing, merging, searching, sorting, storage, cache and the batch download (`download_all`) are the same code as in the
  console version. The console command `portraits` was refactored to use the same `download_all` instead of keeping a copy.

### 9.6 Limitations

- Portraits are downloaded in the same thread as the window, so the window freezes for the time of the download (a wait cursor is shown).
  With the give-up rule of section 8.5 a dead server costs at most three timeouts.
- All cards are rebuilt after every change. This is fine for tens of characters; thousands would need a virtualized list.
- Characters cannot be edited or deleted in the window, only added.
- Window text is not translated; only Ukrainian is provided.

### 9.7 Running

```
python3 -m pip install PyQt6
python3 gui_app.py
```

Demonstration without the real server (see also section 8.7): start `python3 -m http.server 8000` in `samples/portraits`,
run `python3 gui_app.py`, click **Імпорт…** and choose `samples/characters_local.json`, then click **Завантажити портрети**.
The three local characters show real pictures; the others show the placeholder. Pressing the button again changes nothing on the
server: the log of the local server lists every picture only once.

## 10. Deployment

### 10.1 Delivery options

The assignment lists four ways to deliver an application:

| Way | Fits this project? | Decision |
|---|---|---|
| Source code (the user clones the repository and builds) | Possible, but needs Python and `pip install` | Kept for developers and for the reviewer (section 10.4) |
| **Compiled files** (a ready-to-run program) | Yes: PyInstaller packs the Python interpreter, the Qt libraries and the project into one application | **Chosen** for ordinary users |
| **Installer** | On macOS the usual form is a disk image (DMG) that holds the application and a shortcut to the Applications folder | **Chosen**, built from the compiled files |
| Marketplace (App Store) | Needs a paid developer account, signing and review | Rejected |

### 10.2 What is delivered

| Artifact | File | For whom |
|---|---|---|
| Window application in an installer image | `CharacterCatalog-<version>-mac-<arch>.dmg` | Ordinary users |
| The same application as an archive | `CharacterCatalog-<version>-mac-<arch>.zip` | Users who prefer an archive |
| Console tool (one executable) | `catalog-cli-<version>-mac-<arch>.zip` | Users of the terminal |
| Checksums of the three files | `SHA256SUMS.txt` | Verification of the download |
| Source code | the repository | Developers |

`<arch>` is `arm64` (Apple Silicon) or `x86_64` (Intel): a build runs on the kind of processor it was built on.
The files are published as a GitHub release (section 10.8).

### 10.3 Structure of the delivered package

Everything the application needs is inside one application bundle, so the user needs no Python and no libraries:

```
Character Catalog.app/
└── Contents/
    ├── Info.plist                  name, identifier and settings of the application
    ├── MacOS/Character Catalog     the launcher that starts the embedded interpreter
    └── Frameworks, Resources       embedded Python, the PyQt6 and Qt libraries,
                                    and the modules of this project (cli, core, infra, gui)
```

The user data is kept apart from the application, in a folder of the user:

```
~/Library/Application Support/CharacterCatalog/
├── catalog.json                    the character catalog (section 8)
└── portraits/                      the cache of downloaded portraits (section 8.5)
```

Because of this separation, dragging the application to the Trash or replacing it with a new version never destroys user data.

The DMG image contains the application, a shortcut to the **Applications** folder (to drag the application onto),
the `samples` folder with example data and `INSTALL.txt` with the installation instructions.

### 10.4 Dependencies and additional build steps

| Needed for | What |
|---|---|
| Running the delivered application | Nothing: Python and Qt are inside the bundle |
| Running from source | Python 3.9 or newer and `PyQt6` (`pip install -r requirements.txt`); the console version needs no packages |
| Building the application | A Mac, Python 3.9 or newer, the packages of `requirements.txt` and `PyInstaller` (`requirements-build.txt`) |

Steps to build:

```
python3 -m pip install -r requirements.txt -r requirements-build.txt
bash packaging/build_mac.sh
```

Nothing else has to be done by hand. The script and the installation text live in `packaging/`, the name and the version of the
application in `app_info.py`.

### 10.5 Where the data is stored

A program started by a double click from Finder has no writable "current folder", so the installed application must not
save its files there. It uses the standard folder of the user (code in `infra/app_dirs.py`):

| System | Folder |
|---|---|
| macOS | `~/Library/Application Support/CharacterCatalog` |
| Windows | `%APPDATA%\CharacterCatalog` |
| Linux | `$XDG_DATA_HOME/CharacterCatalog`, or `~/.local/share/CharacterCatalog` |

Rules for choosing the catalog file (`default_storage_path`):

1. A path given on the command line (`catalog-cli my.json`) is always used.
2. The environment variable `CHARACTER_CATALOG_HOME`, if set, names the data folder on any system.
3. The delivered application uses the folder of the table above.
4. A run from the source code (`python3 catalog_app.py`) keeps `catalog.json` in the current folder, as before.

The portraits folder is always next to the catalog file, so the console tool and the window of the installed application share
the same data. Folder paths for Windows and Linux are implemented and unit-tested, but no builds are delivered for those systems.

### 10.6 Build process

```mermaid
flowchart TD
    A[Run packaging/build_mac.sh] --> B[Run all tests]
    B -- failed --> X[Stop, nothing is built]
    B -- passed --> C[Build Character Catalog.app with PyInstaller]
    C --> D[Build catalog-cli with PyInstaller]
    D --> E[Smoke test of catalog-cli]
    E --> F[Start the window for a few seconds]
    F --> G[Create the DMG, the ZIP archives and the checksums]
    G --> H[Release files in dist/]
```

Notes on the choices made:

- The tests run first, so a broken program is never packaged.
- `--windowed` makes PyInstaller produce a real `.app` bundle without a terminal window; `--onefile` produces the console tool as a
  single executable; `--exclude-module tkinter` removes an unused module to keep the size down.
- The console tool does not import the window module, so it contains no Qt and is much smaller than the application.
- The smoke tests use a temporary data folder (`CHARACTER_CATALOG_HOME`), so building never touches the data of the person who builds.

### 10.7 Verification

- **Automated tests** (`tests/test_deployment.py`): data folders for every system, the rules of 10.5, the command line (`--version`,
  a catalog path, the argument that Finder adds), the version format, the syntax of the build script and the presence of its stages,
  and the installation text.
- **Smoke tests inside the build script:** the console tool lists the starter characters and creates its data file in the given
  folder; the application bundle starts and keeps running for six seconds.
- **Manual check of the delivered file** (on a Mac that has not built it): open the DMG, drag the application to Applications,
  open it (first launch: right-click, Open), add a character, press Save, quit, start again and see that the character is still there;
  press Import and choose `samples/characters_api.json`.

### 10.8 Release process

1. Raise `VERSION` in `app_info.py` (semantic version `major.minor.patch`).
2. Run `bash packaging/build_mac.sh`; copy nothing by hand.
3. On GitHub create a release with the tag `v<version>` and attach the three files from `dist/` and `SHA256SUMS.txt`.
4. Write the release notes: what is new, which Mac the files are for (`arm64` or `x86_64`), and how to open the application the first time.

Build results are not committed to the repository (`build/`, `dist/` are in `.gitignore`); the releases hold them.

### 10.9 Limitations

- **macOS only.** A build can only be produced on the system it is built for; Windows and Linux packages would need a build on those systems
  (for example with GitHub Actions). Only the data folder logic is prepared for them.
- **Not signed or notarized.** Apple requires a paid developer account for that, so macOS shows a warning at the first launch.
  The user opens the application once with right-click and Open (or removes the quarantine mark with the `xattr` command given in `INSTALL.txt`).
- **Processor type.** A build made on Apple Silicon does not run on an Intel Mac and the other way round.
- **Size.** The application contains Python and Qt, so it is tens of megabytes.
- **No automatic updates.** A new version is installed by replacing the application; the data stays.
- **Start of the console tool.** The single-file executable unpacks itself on every start, so it starts a little slower.

## 11. Command Line Interface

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
| `sync` | `sync [server address]` | Loads the characters from the server (the real service by default) and adds the new ones |
| `update` | `update` | Re-reads the catalog from the file and shows the list |
| `save` | `save` | Writes the catalog to the file |
| `help` | `help` | Table of available commands |
| `exit` | `exit` | Quits; offers to save when there are unsaved changes |

Command names are case-insensitive. Messages are prefixed with `[Успіх]` or `[Помилка]`.
Examples: `search pyro`, `search bow nation=liyue sort=name`, `import samples/characters_api.json`, `portrait hu tao`, `sync http://localhost:8001`.

**Extending the CLI**

- New command: create a subclass of `CatalogCommand` and register it in `CatalogStrategy`.
- New command set (for example for a text game): subclass `CommandStrategy` and pass it to `cli.use_strategy(...)`.
- New output format: subclass `Renderer` and pass it to `cli.display(...)`.

## 12. API / Endpoints

There are no network endpoints in this version. The public programming interface of the core
is described in section 7.6; the one of the CLI is `CLI.use_strategy(strategy)`,
`CLI.exec_command(raw)` and `CLI.display(obj, renderer)`. The application is a client of the
character service: it requests the list of characters (`GET /characters`), every character (`GET /characters/<id>`) and
the pictures (`GET /characters/<id>/card`), see sections 7.9 and 8.5.

## 13. Rollout Plan

1. **Phase 1 (Practical 13):** console catalog with local JSON storage and starter data.
2. **Phase 2 (Practical 14):** parser for the API format, search, filters, sorting, import from a file.
3. **Phase 3 (Practical 15):** portrait download and disk cache, safe file writing, documented persistence.
4. **Phase 4 (Practical 18, this version):** synchronization with the character service (`sync`): the list of ids, one request per
   character, the same parser and merge; final checks of the code and of the documents.
5. **Phase 5 (Practical 16):** desktop window (PyQt6) as a second presentation layer on top of the same core and cache.
6. **Phase 6 (Practical 17):** packaging for macOS (application bundle, DMG installer, console tool), a user data
   folder for the installed application, a GitHub release.
7. **Phase 7 (optional):** text game as another command set (`CommandStrategy`) and its own business logic.

No data migration is needed: the catalog file has a single top-level key and can be extended, and the cache can be
deleted and rebuilt at any time.

## 14. Test Plan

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
- The view model, which holds all the logic of the window, is tested without any window: cards and their data, search, filters and
  sorting, the observer notifications, portrait download, import, adding with invalid data, saving, reloading, filter reset, and
  data shared with the console version.
- The window itself has smoke tests (cards per character, search box, filter and sort drop-downs, placeholder and real portraits,
  status bar, the add dialog). They run in the `offscreen` mode when PyQt6 is installed and are skipped otherwise.
- The batch download rule and the architecture rules (the view model imports no toolkit, only the window imports PyQt6) are tested too.
- The deployment code is tested too: the data folder rules for every system, the command line of both programs, the version format and
  the syntax and the stages of the build script. The build itself is checked by the smoke tests of the script (section 10.7).
- The synchronization is tested against a **real local HTTP server** (the imitation of the service) started inside the tests: the full list,
  one failing character, three failures in a row, a dead server, a wrong list format, wrong addresses, repeated synchronization, and the whole
  chain server, catalog, portrait cache (each picture is requested once). The same scenarios are checked through the console command, the view
  model and the window.
- Manual check: follow section 8.7, then run `python3 catalog_app.py`, `import samples/characters_api.json`,
  `search pyro`, `create`, `save`, `exit`, start again and run `list`. Then run `python3 gui_app.py` and follow section 9.7. To check the delivered application follow section 10.7, and the synchronization follow section 7.9.

Run all tests: `python3 -m pytest`

## 15. Appendix

- Lecture 10 (project design) and the lectures on behavioural patterns.
- Practical 13 (command line interface), 14 (business logic), 15 (data persistence), 16 (graphical interface) and 17 (deployment) assignments.
- PyQt6 and its examples, named in the Practical 16 assignment.
- `tools/fake_api.py`: imitation of the character service for demonstrations and tests.
- PyInstaller, the tool that packs the application (section 10.6); `packaging/`: the build script and the installation text.
- `samples/characters_api.json`: sample data in the API format.
- `samples/characters_local.json` and `samples/portraits/`: sample characters and pictures for the local cache demonstration.

## 16. Review Sign-Off

| Role | Name | Date |
|---|---|---|
| Reviewer | | |
