"""Render static Garden assets for packaging; never edit an installed vault.

The output is ordinary Markdown/Base/Canvas. This maintainer helper is neither
a Garden runtime nor a settings/sync service. Native setup remains supported.
"""
from __future__ import annotations

import hashlib
import json
import unicodedata
import os
import re
from pathlib import Path, PurePosixPath
from typing import Callable

VERSION = "1.5.0"
CORE_PATHS = ["Garden/Home.md", "Garden/Garden.base", "Garden/Start Here.md",
              "Templates/Garden/Garden Note.md", "Garden/Growth.md", "Garden/Garden Workspace.md", "Garden/Setup and removal.md", "Garden/Views reference.md", "Garden/Topics Home.md"]
GUIDE_PATHS = [
    "Lessons/Seed.md", "Lessons/Connect.md", "Lessons/Return.md",
    "Lessons/Session.md", "Lessons/Journal.md", "Lessons/Agent start.md",
    "Lessons/Evidence result.md",
    "Connected example.md",
    "Creator path.md",
    "Examples/Example Debrief.md",
    "Examples/Example Question.md",
    "Examples/Example Exploration Trail.md",
    "Examples/Exploration One.md",
    "Examples/Exploration Two.md",
    "Examples/Read Me.md",
    "Flowcast.md",
    "Garden.md",
    "Guides/Connect Flowcast.md",
    "Guides/Connect Library.md",
    "Guides/Publish Your Garden.md",
    "I want to.md",
    "Library.md",
    "Living journal.md",
    "Molecular Zettelkasten.md",
    "Playbooks/Explore and Build a Pattern Language.canvas",
    "Playbooks/Explore and Build a Pattern Language.md",
    "Playbooks/How Cultivation Works.canvas",
    "Playbooks/How Cultivation Works.md",
    "Playbooks/Recalibrate and Explain.canvas",
    "Playbooks/Recalibrate and Explain.md",
    "Playbooks/Wander and Connect.canvas",
    "Playbooks/Wander and Connect.md",
    "Public notes.md",
    "README.md",
    "Setup and removal.md",
    "Start Here.md",
    "Two loops.canvas",
]
DEFAULTS = {
    "garden_folder": "Garden", "template_folder": "Templates/Garden",
    "examples_folder": "Examples", "home_path": "Garden/Garden Home.md",
    "base_path": "Garden/Garden.base", "readme_path": "README.md", "garden_roots": ["Garden"],
    "topics_folder": None, "sources_folder": None, "source_roots": None,
    "excluded_paths": [],
    "topic_roots": ["Garden"], "idea_roots": ["Garden"],
    "capture_roots": ["Garden"],
    "excluded_roots": ["Raw", "Review", "Wiki", "Schema", "Sessions", "Records/Flowcast"],
    "cultivation_property": "growth", "topics_property": "Topics",
    "growth_stages": [{"name": name} for name in ("Seed", "Sapling", "Tree", "Fruit")],
    "include_marked_scattered": False, "designate_home": True,
    "library_setup_path": None, "creation_page_path": None, "parent_home_path": None,
}


def safe_path(value: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("Choose a nonempty vault-relative path")
    parts = value.split("/")
    if (value.startswith("/") or any(p in {"", ".", ".."} or p.startswith(".") for p in parts)
            or re.search(r'[\\\x00-\x1f\[\]|:#"]', value)):
        raise ValueError(f"Unsupported vault-relative path: {value!r}")
    return PurePosixPath(value).as_posix()


def configuration(values: dict | None = None) -> dict:
    values = values or {}
    unknown = set(values) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown Garden configuration: " + ", ".join(sorted(unknown)))
    config = {**DEFAULTS, **values}
    # New selected destinations remain local to the chosen Garden when omitted.
    if config["topics_folder"] is None:
        config["topics_folder"] = config["garden_folder"] + "/Topics"
    if config["sources_folder"] is None:
        config["sources_folder"] = config["garden_folder"] + "/Sources"
    if config["source_roots"] is None:
        config["source_roots"] = [config["sources_folder"]]
    for key in ("garden_folder", "template_folder", "examples_folder", "home_path", "base_path", "readme_path", "topics_folder", "sources_folder"):
        config[key] = safe_path(config[key])
    for key in ("library_setup_path", "creation_page_path", "parent_home_path"):
        if config[key] is not None:
            config[key] = safe_path(config[key])
    for key in ("garden_roots", "topic_roots", "idea_roots", "capture_roots", "source_roots", "excluded_roots", "excluded_paths"):
        if not isinstance(config[key], list):
            raise ValueError(f"{key} must be an explicit list (empty means no matches)")
        config[key] = sorted(set(safe_path(p) for p in config[key]))
    for key in ("cultivation_property", "topics_property"):
        if not isinstance(config[key], str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 _-]*", config[key]):
            raise ValueError(f"Invalid selected property: {key}")
        if config[key].casefold() in {"tags", "dg-publish", "dg-home", "zettelkasten", "reference", "origin", "sources", "status", "type", "date", "garden-note-id", "garden-redirects"} or config[key].startswith("flowcast-"):
            raise ValueError(f"Reserved or unrelated property cannot be remapped: {config[key]}")
    if config["cultivation_property"].casefold() == config["topics_property"].casefold():
        raise ValueError("Growth and topic mappings must remain distinct")
    stages = config["growth_stages"]
    if not isinstance(stages, list) or len(stages) > 20:
        raise ValueError("Choose an ordered list of at most 20 growth definitions")
    seen = set()
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) - {"name", "icon", "color"}:
            raise ValueError("A growth definition has name and optional icon/color")
        name = stage.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[\w][\w -]{0,59}", name) or name.casefold() in seen:
            raise ValueError("Growth names must be unique, plain and nonempty")
        seen.add(name.casefold())
        if "icon" in stage and (not isinstance(stage["icon"], str) or len(stage["icon"]) > 12 or re.search(r'[<>\x00-\x1f]', stage["icon"])):
            raise ValueError("Choose a short plain growth icon")
        if "color" in stage and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(stage["color"])):
            raise ValueError("Growth colour must be a hexadecimal RGB colour")
    for key in ("include_marked_scattered", "designate_home"):
        if not isinstance(config[key], bool):
            raise ValueError(f"{key} must be boolean")
    config["growth_stages"] = [dict(stage) for stage in stages]
    return config


def asset_map(*, core_only: bool = False) -> dict[str, str]:
    result = {path: path for path in CORE_PATHS}
    result["Garden/Start Here.md"] = "Garden/Help.md"
    result["Templates/Garden/Garden Note.md"] = "_templates/Garden Note.md"
    result.update({"README.md": "Garden/README.md", "LICENSE": "LICENSE"})
    if core_only:
        return result
    result["Garden/Ideas Home.md"] = "Garden/Ideas Home.md"
    result["Garden/Ideas reference.md"] = "Garden/Ideas reference.md"
    result["Garden/Exploration Trails.md"] = "Garden/Exploration Trails.md"
    for name in ("Question Seed", "Topic Map", "Debrief", "Episode", "Feedback Log", "Exploration Trail"):
        result[f"Templates/Garden/{name}.md"] = f"_templates/{name}.md"
    for name in ("Topics", "Questions", "Sources"):
        result[f"Garden/{name}/.gitkeep"] = f"Garden/{name}/.gitkeep"
    for relative in GUIDE_PATHS:
        path = "Garden/Guide Garden/" + relative
        result[path] = path
    return result


def rendered_paths(config: dict) -> dict[str, str]:
    result = {}
    for path in asset_map():
        if path == "Garden/Home.md":
            target = config["home_path"]
        elif path == "Garden/Start Here.md":
            target = config["garden_folder"] + "/Garden Help.md"
        elif path == "README.md":
            target = config["readme_path"]
        elif path == "Garden/Garden.base":
            target = config["base_path"]
        elif path.startswith("Garden/Topics/"):
            target = config["topics_folder"] + path[len("Garden/Topics"):]
        elif path.startswith("Garden/Sources/"):
            target = config["sources_folder"] + path[len("Garden/Sources"):]
        elif path.startswith("Garden/"):
            target = config["garden_folder"] + path[len("Garden"):]
        elif path.startswith("Templates/Garden/"):
            target = config["template_folder"] + path[len("Templates/Garden"):]
        elif path.startswith("Examples/"):
            target = config["examples_folder"] + path[len("Examples"):]
        else:
            target = path
        result[path] = safe_path(target[:-9]) + "/.gitkeep" if target.endswith("/.gitkeep") else safe_path(target)
    portable_paths = [unicodedata.normalize("NFC", p).casefold()
                      for p in [*result.values(), "kit-manifest.json"]]
    if len(set(portable_paths)) != len(portable_paths):
        raise ValueError("Garden asset destinations collide")
    files = set(portable_paths)
    for path in portable_paths:
        parts = path.split("/")
        if any("/".join(parts[:i]) in files for i in range(1, len(parts))):
            raise ValueError("Garden asset file and parent directory collide")
    return result


def shared_exclusions(config: dict) -> list[str]:
    return sorted(set(config["excluded_roots"] + [config["template_folder"], config["examples_folder"],
        config["garden_folder"] + "/Guide Garden", config["garden_folder"] + "/Playbooks",
        config["garden_folder"] + "/Guides", config["garden_folder"] + "/Examples"]))


def folder_expr(roots: list[str]) -> str:
    return " || ".join(f"file.inFolder({json.dumps(p)})" for p in roots) or "false"


def base_payload(config: dict) -> dict:
    def omit_file(path):
        variants = [path, path[:-3]] if path.endswith(".md") else [path]
        return " && ".join(f"file.path != {json.dumps(p)}" for p in variants)
    exclusions = [f"!file.inFolder({json.dumps(p)})" for p in shared_exclusions(config)]
    exclusions += [omit_file(p) for p in config["excluded_paths"]]
    paths = rendered_paths(config)
    for path in ("Garden/Home.md", "Garden/Garden Workspace.md", "Garden/Start Here.md", "Garden/Ideas Home.md", "Garden/Ideas reference.md", "Garden/Setup and removal.md", "Garden/Views reference.md", "Garden/Growth.md", "Garden/Exploration Trails.md", "Garden/Topics Home.md"):
        exclusions.append(omit_file(paths[path]))
    exclusions.append(omit_file(config["garden_folder"] + "/README.md"))
    growth = "note[" + json.dumps(config["cultivation_property"]) + "]"
    growth_column = "note." + config["cultivation_property"]
    topic_key = json.dumps(config["topics_property"])
    topics = "note[" + topic_key + "]"
    candidates = "[" + ", ".join([f'if({growth}, {growth}, "")', *(
        f'if(file.hasTag({json.dumps(stage.lower())}), {json.dumps(stage)}, "")'
        for stage in (s["name"] for s in config["growth_stages"]))]) + "]"
    formulas = {
        "gardenScope": folder_expr(config["garden_roots"]),
        "topicScope": folder_expr(config["topic_roots"]),
        "topicHub": f'file.inFolder({json.dumps(config["topics_folder"])}) || file.hasTag("topic")',
        "sourceScope": folder_expr(config["source_roots"]),
        "ideaScope": folder_expr(config["idea_roots"]),
        "growthValues": candidates + '.flat().filter(value != "").unique()',
        "cultivation": 'if(formula.growthValues.length > 1, "Ambiguous", formula.growthValues.join(""))',
        "topicMatch": f'if(this.file.ext == "md" && note.keys().contains({topic_key}) && {topics}, list({topics}).contains(this.file), false) && file.path != this.file.path',
        "topicsUpper": 'if(note.keys().contains("Topics"), list(note["Topics"]).unique(), [])',
        "topicsLower": 'if(note.keys().contains("topics"), list(note["topics"]).unique(), [])',
        "topicStatus": 'if(note.keys().contains("Topics") && note.keys().contains("topics") && (formula.topicsUpper.filter(!formula.topicsLower.contains(value)).length > 0 || formula.topicsLower.filter(!formula.topicsUpper.contains(value)).length > 0), "Topics/topics disagree", "")',
        "ideaKind": 'file.hasTag("idea") || if(Zettelkasten, list(Zettelkasten).contains("Idea"), false) || note["flowcast-note-kind"] == "idea"',
    }
    presentation = growth
    for stage in reversed(config["growth_stages"]):
        label = " ".join(filter(None, [stage.get("icon"), stage["name"]]))
        presentation = f'if({growth} == {json.dumps(stage["name"])}, {json.dumps(label, ensure_ascii=False)}, {presentation})'
    formulas["growthPresentation"] = presentation
    if config["include_marked_scattered"]:
        formulas["gardenScope"] = '(' + formulas["gardenScope"] + ') || file.hasTag("digitalgarden")'
    formulas["noteType"] = ""
    # A supplied form wins; tags provide a fallback, never synchronization.
    tag_type = 'if(file.inFolder(' + json.dumps(config["garden_folder"] + '/Questions') + '), "Question", if(file.inFolder(' + json.dumps(config["topics_folder"]) + '), "Topic", "Note"))'
    for tag, name in reversed([("question", "Question"), ("idea", "Idea"), ("atom", "Atom"), ("molecule", "Molecule"), ("alloy", "Alloy"), ("source", "Source"), ("topic", "Topic"), ("fleetingnote", "Fleeting"), ("fleetingnotes", "Fleeting"), ("dailynote", "Daily"), ("dailynotes", "Daily")]):
        tag_type = 'if(file.hasTag(' + json.dumps(tag) + '), ' + json.dumps(name) + ', ' + tag_type + ')'
    tag_type = 'if(note["flowcast-note-kind"] == "idea", "Idea", ' + tag_type + ')'
    for name in reversed(["Atom", "Molecule", "Alloy", "Source", "Fleeting", "Idea", "Topic", "MoC", "Digital Garden"]):
        tag_type = 'if(if(Zettelkasten, list(Zettelkasten).contains(' + json.dumps(name) + '), false), ' + json.dumps(name) + ', ' + tag_type + ')'
    formulas["noteType"] = tag_type
    columns = ["file.name", "note." + config["topics_property"], growth_column, "file.ctime", "file.mtime"]
    def view(name: str, predicate: str, *, compact: bool = False, limit: int | None = 30, group: str | None = None) -> dict:
        item = {"type": "table", "name": name, "filters": predicate,
                "order": ["file.name", growth_column] if compact else list(columns)}
        if limit is not None: item["limit"] = limit
        if group: item["groupBy"] = {"property": group, "direction": "ASC"}
        return item
    public = 'note["dg-publish"] == true'
    unpublished = 'note["dg-publish"] != true'
    views = [view("Published", public, limit=None),
             view("Unpublished", unpublished, limit=None, group="formula.noteType"),
             view("Recently updated", public, limit=10),
             view("Current questions", public + ' && formula.noteType == "Question"', limit=10),
             view("Public by topic", public, limit=None, group=config["topics_property"]),
             view("All notes", "formula.gardenScope", limit=None),
             view("Compact", "formula.gardenScope", compact=True)]
    for item in views[2:4]: item["sort"] = [{"property": "file.mtime", "direction": "DESC"}]
    views.extend([view("By growth", "formula.gardenScope", limit=None, group=growth_column),
                  view("Published compact", public, compact=True, limit=10),
                  view("Unpublished compact", unpublished, compact=True, limit=10),
                  view("Recent Topics", "formula.topicHub", limit=10)])
    for item in views[-3:]: item["sort"] = [{"property": "file.mtime", "direction": "DESC"}]
    views.extend([view("Topic hubs", "formula.topicHub", limit=None),
                  view("Source references", "formula.sourceScope", limit=None),
                  view("Idea notes", "formula.ideaScope && formula.ideaKind"),
                  view("All idea notes", "formula.ideaScope && formula.ideaKind", limit=None),
                  view("Ideas from this topic", "formula.topicScope && formula.topicMatch && formula.ideaKind"),
                  view("All from this topic", "formula.topicScope && formula.topicMatch", limit=None),
                  view("Topic compact", "formula.topicScope && formula.topicMatch", compact=True)])
    for shape in ("Atom", "Molecule", "Alloy"):
        views.append(view(shape + "s from this topic", 'formula.topicScope && formula.topicMatch && (' +
                          f'file.hasTag("{shape.lower()}") || if(Zettelkasten, list(Zettelkasten).contains("{shape}"), false))'))
    eligible = sorted(set(config["garden_roots"] + config["topic_roots"] + config["idea_roots"] + config["source_roots"] + [config["topics_folder"]]))
    eligibility = folder_expr(eligible)
    if config["include_marked_scattered"]: eligibility = '(' + eligibility + ') || file.hasTag("digitalgarden")'
    return {"filters": {"and": ['file.ext == "md"', '(' + eligibility + ')', *exclusions]}, "formulas": formulas,
            "properties": {"file.name": {"displayName": "Note"},
                           "note." + config["topics_property"]: {"displayName": config["topics_property"]},
                           growth_column: {"displayName": config["cultivation_property"]},
                           "formula.cultivation": {"displayName": "Stage check (property/tags)"},
                           "formula.growthPresentation": {"displayName": "Growth label"},
                           "formula.topicStatus": {"displayName": "Topics check"},
                           "formula.noteType": {"displayName": "Note type"},
                           "file.ctime": {"displayName": "Created"},
                           "file.mtime": {"displayName": "Last edited"}}, "views": views}


def base_yaml(config: dict) -> str:
    """Emit only our generated Base schema, using JSON-quoted YAML scalars.

    Like the repo's Markdown writers, quoting uses the standard library. This
    is not a parser or serializer for arbitrary user-authored YAML.
    """
    payload = base_payload(config)
    quote = lambda value: json.dumps(value, ensure_ascii=False)
    lines = ["filters:", "  and:"]
    lines.extend("    - " + quote(value) for value in payload["filters"]["and"])
    lines.append("formulas:")
    lines.extend(f"  {key}: {quote(value)}" for key, value in payload["formulas"].items())
    lines.append("properties:")
    for key, value in payload["properties"].items():
        lines.extend([f"  {quote(key)}:", f"    displayName: {quote(value['displayName'])}"])
    lines.append("views:")
    for view in payload["views"]:
        lines.append(f"  - type: {quote(view['type'])}")
        for key, value in view.items():
            if key == "type":
                continue
            if key == "groupBy":
                lines.extend(["    groupBy:", "      property: " + quote(value["property"]), "      direction: " + quote(value["direction"])])
            elif key == "sort":
                lines.append("    sort:")
                for rule in value:
                    lines.extend(["      - property: " + quote(rule["property"]), "        direction: " + quote(rule["direction"])])
            elif key == "order":
                lines.append("    order:")
                lines.extend("      - " + quote(column) for column in value)
            else:
                lines.append(f"    {key}: {quote(value)}")
    return "\n".join(lines) + "\n"


def dql_source(config: dict) -> str:
    # Empty include never falls back to an exclude-only / all-vault query.
    if not config["capture_roots"]:
        return 'FROM ""\nWHERE false'
    include = " OR ".join(json.dumps(p) for p in config["capture_roots"])
    exclude = "".join(" AND -" + json.dumps(p) for p in shared_exclusions(config))
    support = [rendered_paths(config)[p] for p in
               ("Garden/Home.md", "Garden/Garden Workspace.md", "Garden/Start Here.md", "Garden/Ideas Home.md", "Garden/Ideas reference.md", "Garden/Setup and removal.md", "Garden/Views reference.md", "Garden/Growth.md", "Garden/Exploration Trails.md", "Garden/Topics Home.md")]
    support += config["excluded_paths"]
    return f"FROM ({include}){exclude}" + "".join(" AND -" + json.dumps(p) for p in support)


def scope_help(config: dict) -> str:
    describe = lambda roots: ", ".join(f"`{root}`" for root in roots) or "empty (no matches)"
    return "\n".join([
        "> Fresh capture scope: " + describe(config["capture_roots"]) + ".",
        "> Dedicated idea scope: " + describe(config["idea_roots"]) + ".",
        "> Both views exclude: " + describe(shared_exclusions(config)) + ".",
        "> Capture views also omit Home, Start Here, Ideas Home, Growth, Trail help and explicitly excluded notes.",
    ])


def reset_rendered_ideas_scope(text: str, source_config: dict, *, expected_recipes: int = 4, has_scope_help: bool = True) -> str:
    """Recover authoring slots only from the known, verified starter recipes."""
    lines = [re.escape(line) for line in dql_source(source_config).splitlines()]
    pattern = r"(?m)^(?P<quote>> |)" + r"$\n(?P=quote)".join(lines) + "$"
    text, count = re.subn(pattern, lambda match: match["quote"] + "<!-- GARDEN_CAPTURE_SOURCE -->", text)
    if count != expected_recipes:
        raise ValueError("Garden starter capture recipes changed; restore the exact packaged component")
    if not has_scope_help:
        return text
    previous_help = scope_help(source_config)
    # Components packaged before scope help was rendered carry this fixed prose.
    legacy_help = ("> Fresh capture and idea scope is `Garden`, excluding support assets, templates,\n"
                   "> examples, configured Library and generated-record folders. Add Daily/Journal")
    if text.count(previous_help) == 1:
        return text.replace(previous_help, "> <!-- GARDEN_SCOPE_HELP -->")
    if text.count(legacy_help) == 1:
        return text.replace(legacy_help, "> <!-- GARDEN_SCOPE_HELP -->\n> Add Daily/Journal")
    raise ValueError("Garden starter scope help changed; restore the exact packaged component")


def growth_help(config: dict) -> str:
    rows = ["Selected property: `" + config["cultivation_property"] + "`. Order is a display choice.", "", "| Level | Icon | Colour |", "| --- | --- | --- |"]
    rows += [f"| {s['name']} | {s.get('icon', '')} | " + (f'<span style="color: {s["color"]}">●</span> {s["color"]}' if s.get("color") else "") + " |" for s in config["growth_stages"]]
    if not config["growth_stages"]:
        rows.append("No named levels selected. Use All notes and leave the property blank if useful.")
    return "\n".join(rows)


def render_growth_blocks(text: str, config: dict) -> str:
    views = "![[" + config["base_path"] + "#By growth]]"
    for key, value in (("VIEWS", views), ("HELP", growth_help(config))):
        pattern = r"<!-- GARDEN_GROWTH_" + key + r"_START -->.*?<!-- GARDEN_GROWTH_" + key + r"_END -->"
        text = re.sub(pattern, lambda m: f"<!-- GARDEN_GROWTH_{key}_START -->\n{value}\n<!-- GARDEN_GROWTH_{key}_END -->", text, flags=re.S)
    return text


def capture_query(config: dict, *, limit: int | None = None, flatten: bool = False) -> str:
    """A read-only Dataview view; distinguish its lowercase alias from authored captures."""
    query = 'TABLE WITHOUT ID file.link AS "Source", Idea, idea\n' + dql_source(config)
    query += '\nWHERE (Idea OR idea) AND file.path != this.file.path\nSORT file.path ASC'
    if limit is not None: query += "\nLIMIT " + str(limit)
    script = r'''const result = await dv.query(`QUERY`);
if (!result.successful) dv.paragraph(result.error);
else {
  const rows = [];
  const asList = value => value == null ? [] : Array.isArray(value) ? value : [value];
  for (const [source, upper, lower] of result.value.values) {
    const captures = [...asList(upper)];
    if (lower != null) {
      let authoredLower = upper == null || !dv.equal(upper, lower);
      if (!authoredLower) {
        const file = app.vault.getAbstractFileByPath(source.path);
        if (!file) continue;
        const cache = app.metadataCache.getFileCache(file);
        let body = await dv.io.load(source.path);
        for (const section of [...(cache?.sections || [])].reverse()) {
          if (section.type === "code") body = body.slice(0, section.position.start.offset) + " ".repeat(section.position.end.offset - section.position.start.offset) + body.slice(section.position.end.offset);
        }
        authoredLower = Object.prototype.hasOwnProperty.call(cache?.frontmatter || {}, "idea") || /(?:^|\n)[ \t]*(?:>[ \t]*)*(?:[-*+]\s+)?idea::|[[(]idea::/.test(body);
      }
      if (authoredLower) captures.push(...asList(lower));
    }
    ROWS
  }
  dv.table(["Source", "Idea"], rows);
}'''
    return "```dataviewjs\n" + script.replace("QUERY", query.replace("`", "\\`").replace("${", "\\${")).replace("ROWS", 'for (const capture of captures) rows.push([source, capture]);' if flatten else 'rows.push([source, captures]);') + "\n```"


def restore_render_slots(text: str, slots: list[dict]) -> str:
    """Reopen attested maintainer slots in memory, never in delivered editable notes."""
    previous = 0
    for slot in slots:
        start, end = slot["start"], slot["end"]
        if not (previous <= start <= end <= len(text)) or not re.fullmatch(r"GARDEN_[A-Z_]+", slot["name"]) or slot.get("prefix", "") not in {"", "> "}:
            raise ValueError("Invalid Garden render slot")
        if hashlib.sha256(text[start:end].encode()).hexdigest() != slot["sha256"]:
            raise ValueError("Garden render slot changed")
        previous = end
    for slot in reversed(slots):
        prefix = slot.get("prefix", "")
        replacement = prefix + "<!-- " + slot["name"] + "_START -->\n" + text[slot["start"]:slot["end"]] + "\n" + prefix + "<!-- " + slot["name"] + "_END -->"
        text = text[:slot["start"]] + replacement + text[slot["end"]:]
    return text


def clean_render_slots(text: str) -> tuple[str, list[dict]]:
    pattern = r"(?m)^(?P<prefix>> |)<!-- (?P<name>GARDEN_[A-Z_]+)_START -->\n(?P<body>[\s\S]*?)^(?P=prefix)<!-- (?P=name)_END -->"
    chunks, slots, offset = [], [], 0
    for match in re.finditer(pattern, text):
        chunks.append(text[offset:match.start()]);body = match["body"].strip("\n")
        start = sum(len(chunk) for chunk in chunks);chunks.append(body)
        slots.append({"name": match["name"], "prefix": match["prefix"], "start": start, "end": start + len(body), "sha256": hashlib.sha256(body.encode()).hexdigest()})
        offset = match.end()
    chunks.append(text[offset:]);clean = "".join(chunks)
    if re.search(r"<!--\s*GARDEN_", clean): raise ValueError("Unrendered Garden packaging marker")
    return clean, slots

def stage_garden(stage: Path, read: Callable[[str], bytes], *, source_commit: str,
                 values: dict | None = None, core_only: bool = False,
                 source_values: dict | None = None, source_slots: dict | None = None) -> dict:
    config = configuration(values)
    paths = rendered_paths(config)
    source_config = configuration(source_values)
    source_paths = rendered_paths(source_config)
    mapping = asset_map(core_only=core_only)
    rendered_slots = {}
    for path, source in mapping.items():
        data = read(source)
        if path != "LICENSE":
            text = data.decode("utf-8")
            if source_slots is not None:
                text = restore_render_slots(text, source_slots.get(source, []))
            if path in {"Garden/Ideas Home.md", "Garden/Ideas reference.md"} and source_values is not None:
                text = reset_rendered_ideas_scope(text, source_config,
                    expected_recipes=1 if path == "Garden/Ideas Home.md" else 3,
                    has_scope_help=path == "Garden/Ideas reference.md")
            # Replace only explicit file references, longest first, simultaneously.
            refs = {}
            for logical, after in paths.items():
                before = source_paths[logical]
                refs[before] = after
                refs[logical] = after
                if before.endswith(".md"):
                    refs[before[:-3]] = after[:-3]
                    refs[logical[:-3]] = after[:-3]
            refs[source_config["topics_folder"]] = config["topics_folder"]
            refs[source_config["sources_folder"]] = config["sources_folder"]
            for suffix in ("Questions", "Guide Garden"):
                refs[source_config["garden_folder"] + "/" + suffix] = config["garden_folder"] + "/" + suffix
            refs[source_config["template_folder"]] = config["template_folder"]
            # Match an explicit path token, not the suffix inside Human/Garden.
            # Folder prefixes may be followed by / (e.g. a human example Topic).
            pattern = r"(?<![\w/.-])(?:" + "|".join(re.escape(k) for k in sorted(refs, key=len, reverse=True)) + r")(?![\w.-])"
            text = re.sub(pattern, lambda m: refs[m.group()], text)
            source_growth = source_config["cultivation_property"]
            source_topics = source_config["topics_property"]
            properties = {source_growth: config["cultivation_property"], source_topics: config["topics_property"]}
            property_pattern = r'\b(?:' + "|".join(re.escape(k) for k in sorted(properties, key=len, reverse=True)) + r')(?=[:`])'
            text = re.sub(property_pattern, lambda m: properties[m.group()], text)
            if path.startswith("Templates/Garden/"):
                first = config["growth_stages"][0]["name"] if config["growth_stages"] else ""
                text = re.sub(r'(?m)^' + re.escape(config["cultivation_property"]) + r':.*$', lambda m: config["cultivation_property"] + ": " + json.dumps(first, ensure_ascii=False), text, count=1)
            if config["library_setup_path"]:
                entry = "Open [[" + (config["library_setup_path"][:-3] if config["library_setup_path"].endswith(".md") else config["library_setup_path"]) + "|LLM Wiki Help]] for the optional source and agent workflow."
            else:
                entry = "LLM Wiki is optional. If you use it, open its own LLM Wiki Help for setup."
            text = re.sub(r"<!-- GARDEN_LIBRARY_ENTRY_START -->.*?<!-- GARDEN_LIBRARY_ENTRY_END -->",
                          lambda m: "<!-- GARDEN_LIBRARY_ENTRY_START -->\n" + entry + "\n<!-- GARDEN_LIBRARY_ENTRY_END -->", text, flags=re.S)
            parent = config["parent_home_path"] or paths["Garden/Home.md"]
            text = re.sub(r"<!-- GARDEN_PARENT_START -->.*?<!-- GARDEN_PARENT_END -->",
                          lambda m: "<!-- GARDEN_PARENT_START -->\n[[" + parent.removesuffix(".md") + "|Back to " + ("Vault Home" if config["parent_home_path"] else "Garden Home") + "]] · [[" + paths["Garden/Start Here.md"].removesuffix(".md") + "|Help]]\n<!-- GARDEN_PARENT_END -->", text, flags=re.S)
            creation = config["creation_page_path"]
            create_link = "[[" + (creation[:-3] if creation and creation.endswith(".md") else creation or "") + "|Create a note]]"
            recipes = {
                "QUESTION": ("1. Open " + create_link + " → **Question**, and name it **My digital garden**. The note opens in `" + config["garden_folder"] + "/Questions`." if creation else "1. Create **My digital garden.md** in `" + config["garden_folder"] + "/Questions`, then use **Templates: Insert template → Question Seed**."),
                "TOPIC": ("1. Open " + create_link + " → **Topic**, and name it **Digital gardening**. The note opens in `" + config["topics_folder"] + "`." if creation else "1. Create **Digital gardening.md** in `" + config["topics_folder"] + "`, then use **Templates: Insert template → Topic Map**."),
                "DAILY": ("For today’s entry, open " + create_link + " → **Daily note**. It invokes Core Daily Notes, using the same configured template and filename as the native calendar button. The starter retains the original MZ Full default and Week/Day filename." if creation else "For today’s entry, create an ordinary dated note in your own journal folder."),
                "IDEA": ("Open " + create_link + " → **Idea** for a plain note from the original MZ Idea template. Flowcast capture is optional." if creation else "Create an ordinary note in your selected writing folder and add the idea tag when useful."),
                "TOPIC_NOTE": ("Open " + create_link + " → **Topic** to begin a shared Topic." if creation else "Create a note in `" + config["topics_folder"] + "` and use **Templates: Insert template → Topic Map**."),
                "NOTE": ("Open " + create_link + " to begin a Garden note or Question in its selected collection." if creation else "Create a note in your chosen writing folder and use **Templates: Insert template → Garden Note** when useful. An ordinary note works too."),
            }
            for key, recipe in recipes.items():
                text = re.sub(r"<!-- GARDEN_" + key + "_CREATION_START -->.*?<!-- GARDEN_" + key + "_CREATION_END -->",
                              lambda m, recipe=recipe, key=key: "<!-- GARDEN_" + key + "_CREATION_START -->\n" + recipe + "\n<!-- GARDEN_" + key + "_CREATION_END -->", text, flags=re.S)
            if path == "Garden/Setup and removal.md" and creation:
                shared = "In Wanderloots Starter Vault, keep Human/Topics, Human/Ideas, Human/Journal and Human/Sources: they hold shared human writing. Plain Idea creation uses Templates/MZ/Idea Template.md; Core Daily uses the original MZ Full template and Templater. Keep those templates when using these routes.\n\nSkipping LLM Wiki leaves human creation available; its _templates folder holds managed AI templates. Disabling Flowcast leaves plain Idea and Core Daily available; retain any private history you need. Garden Base supports shared Topic Map embeds and MZ Home’s shared Topics link. Keep it while using those views. After deleting the guide, return through Vault Home, Create a note or Garden Workspace."
                text = re.sub(r"<!-- GARDEN_COMPONENT_REMOVAL_START -->.*?<!-- GARDEN_COMPONENT_REMOVAL_END -->",
                    lambda m: "<!-- GARDEN_COMPONENT_REMOVAL_START -->\n" + shared + "\n<!-- GARDEN_COMPONENT_REMOVAL_END -->", text, flags=re.S)
            for key, limit, flatten in (("MAIN", 30, False), ("ALL", None, False), ("CAPTURES", None, True), ("RECOVERY", None, True)):
                query = capture_query(config, limit=limit, flatten=flatten)
                pattern = r"(?m)^(?P<prefix>> |)<!-- GARDEN_CAPTURE_" + key + r"_START -->.*?^(?P=prefix)<!-- GARDEN_CAPTURE_" + key + r"_END -->"
                text = re.sub(pattern, lambda m, query=query, key=key: m["prefix"] + "<!-- GARDEN_CAPTURE_" + key + "_START -->\n" + "\n".join(m["prefix"] + line for line in query.splitlines()) + "\n" + m["prefix"] + "<!-- GARDEN_CAPTURE_" + key + "_END -->", text, flags=re.S)
            text = render_growth_blocks(text, config)
            text = re.sub(r'(?m)^(> )?<!-- GARDEN_CAPTURE_SOURCE -->$',
                          lambda m: "\n".join((m.group(1) or "") + line for line in dql_source(config).splitlines()), text)
            text = text.replace("> <!-- GARDEN_SCOPE_HELP -->", scope_help(config))
            if path == "Garden/Home.md" and not config["designate_home"]:
                text = text.replace("dg-home: true\n", "")
            text, rendered_slots[path] = clean_render_slots(text)
            data = text.encode()
        if path == "Garden/Garden.base":
            data = base_yaml(config).encode()
        target = stage / paths[path]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    entries = [{"path": paths[path], "source_path": source, "sha256": hashlib.sha256((stage / paths[path]).read_bytes()).hexdigest(),
                "classification": "starter_asset", "installed_policy": "preserve_customized_selective_adoption",
                "render_slots": rendered_slots.get(path, [])}
               for path, source in sorted(mapping.items())]
    manifest = {"schema_version": "1.0.0", "product_id": "digital-garden-v1", "component_version": VERSION,
                "source_commit": source_commit, "release_state": "development_unpublished",
                "complete": not core_only, "file_count": len(entries) + 1, "configuration": config,
                "entries": entries, "manifest_hash_rule": "All payload entries hashed; manifest excluded from its own hash"}
    (stage / "kit-manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    # Stable package bytes for an identical selected configuration/source.
    for path in stage.rglob("*"):
        if path.is_file():
            os.utime(path, (946728000, 946728000))
    return manifest
