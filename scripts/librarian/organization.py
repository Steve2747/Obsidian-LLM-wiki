"""Reviewed structural organization over the canonical file transaction engine.

No synthesis, metadata normalization, semantic deduplication or source retirement.
"""
from __future__ import annotations
import base64
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import shutil
import stat
import subprocess
from uuid import uuid4
import unicodedata
from urllib.parse import unquote

from .contracts import content_sha256, canonical_json
from .locations import LOCATION_REL, ENTRY_PAGES, project_entry_links, contained, location_record, resolve_locations, safe_relative
from .isolation import require_runtime
from .knowledge_systems import read_frontmatter_tags, _selector_matches
from .settings import load_effective_policy
from .storage import atomic_write_json, read_json, file_lock
from .paths import checkpoint_path, receipt_path, receipt_index_path
from .transactions import apply_transaction, finalize_transaction, recover_transaction, file_sha256, incomplete_transactions, RecoveryConflict, transaction_write_preflight, path_io_problem, io_error_reason, directory_metadata, directory_sha256, DIRECTORY_OPERATIONS
from .transactions import file_mode, file_mode_matches
from .runs import RunRecorder, utc_now
from .logs import index_receipt

EXCLUDED = {".git", ".obsidian", ".flow-env", ".smart-env", ".trash", ".aws", ".ssh", ".wanderloots-llm-wiki", "node_modules"}
ASSETS = {".md", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf", ".mp3", ".wav", ".mp4", ".webm"}
LIBRARY_FOLDERS = {"Raw", "Review", "Wiki", "Schema", "scripts", "rail", "automation", "docs", "bonus", "Canvases", "_templates", ".agents", ".wanderloots-products", "bundled-components"}
LIBRARY_OPERATIONS = {"library_consolidation", "library_relocation", "library_reconnect", "library_attach"}
CONTROL = ".wanderloots-llm-wiki/durable/organization"
ACTIVE = ".wanderloots-llm-wiki/runtime/organization-active.json"

class OrganizationError(ValueError):
    pass

def _within(path, scope):
    return scope == "." or path == scope or path.startswith(scope + "/")

def _key(value):
    return unicodedata.normalize("NFC", value).casefold()

def _denial(vault, relative, *, mutation=False):
    locations = resolve_locations(vault)
    library = locations.library_root
    from .isolation import requested_mode
    if requested_mode(library) == "library_only":
        try:locations.note_path(relative)
        except ValueError:return "Library-only source access unavailable"
    if not (library / "Schema/librarian-policy.json").is_file():
        return None
    effective = load_effective_policy(library)
    policy = effective["knowledge_systems"]
    canonical = locations.note_relative(relative)
    values=effective.get('user_settings',{})
    if not mutation and values.get('molecular_zettelkasten','off')=='off':
        from .molecular import DEFAULT_ROOT
        configured=values.get('molecular_zettelkasten_root','inherit')
        roots=[DEFAULT_ROOT if configured=='inherit' else configured,*values.get('molecular_discovery_roots',[])]
        if locations.components.get('molecular'):roots.append(locations.components['molecular'])
        if any(scope and _within(canonical,locations.note_relative(scope)) for scope in roots):
            return 'Molecular is off; preserve the existing collection and use a separate explicit handoff'
    rules = [r for r in policy["protections"] if r["enabled"] and any(_within(canonical,s) for s in r["roots"]) and r["effect"] in ({"no_read","no_write"} if mutation else {"no_read"})]
    # Folder exclusions win before any local tag/frontmatter inspection.
    for rule in rules:
        if not rule.get("tag_selector"):return rule["effect"]
    for rule in rules:
        selector = rule.get("tag_selector")
        if selector:
            # Read only bounded frontmatter after unconditional folder exclusions.
            if not _selector_matches(selector, read_frontmatter_tags(contained(vault,relative))):
                continue
        return rule["effect"]
    return None

def _inventory(vault, roots, *, consolidation=False, python_sources=()):
    files, excluded, blocked = [], [], []
    total_bytes=0
    for selected in roots:
        safe_relative(selected,allow_root=True,portable=False)
        if not consolidation and any(part in EXCLUDED or part.startswith('.env') for part in PurePosixPath(selected).parts):
            blocked.append({"path":selected,"reason":"excluded source selection"});continue
        base = contained(vault,selected)
        problem=path_io_problem(base)
        if problem:
            blocked.append({"path":selected,"reason":problem});continue
        if selected!='.' and _denial(vault,selected):
            blocked.append({'path':selected,'reason':'no_read'});continue
        if base.is_file():
            candidates=[base]
        else:
            candidates=[]
            def walk_error(exc):
                blocked.append({'path':str(exc.filename or base),'reason':io_error_reason(exc)})
            for current, dirs, names in os.walk(base,followlinks=False,onerror=walk_error):
                current=Path(current)
                retained=[]
                for name in sorted(dirs):
                    p=current/name;rel=p.relative_to(vault).as_posix()
                    if p.is_symlink():blocked.append({"path":rel,"reason":"symlink"});continue
                    if name in {'.flow-env','.git','.obsidian','.smart-env','.aws','.ssh','node_modules'} or (not consolidation and (name.startswith('.') or name in EXCLUDED)) or (consolidation and (rel.startswith('.wanderloots-llm-wiki/runtime') or '/.wanderloots-llm-wiki/runtime' in rel)):
                        excluded.append({"path":rel,"reason":"private/runtime/configuration store"});continue
                    if _denial(vault,rel):
                        blocked.append({"path":rel,"reason":"no_read"});continue
                    problem=path_io_problem(p)
                    if problem:
                        blocked.append({'path':rel,'reason':problem});continue
                    retained.append(name)
                dirs[:]=retained
                candidates.extend(current/name for name in sorted(names))
        for p in candidates:
            rel=p.relative_to(vault).as_posix()
            if p.is_symlink():blocked.append({"path":rel,"reason":"symlink"});continue
            if consolidation and p.parent.name=='__pycache__':
                cache=re.fullmatch(r'(.+)\.cpython-\d+(?:\.opt-[012])?\.pyc',p.name)
                source_path=(p.parent.parent/(cache.group(1)+'.py')).relative_to(vault).as_posix() if cache else None
                if source_path in python_sources and contained(vault,source_path).is_file():
                    excluded.append({'path':rel,'reason':'rebuildable declared-source Python cache; retained at old location'})
                    continue
            if p.name.startswith('.env') or p.suffix.lower() in {'.db','.sqlite','.sqlite3','.key','.pem'}:
                excluded.append({'path':rel,'reason':'credentials/database'});continue
            problem=path_io_problem(p)
            if problem:
                blocked.append({'path':rel,'reason':problem});continue
            try:info=p.stat()
            except OSError as exc:
                blocked.append({'path':rel,'reason':io_error_reason(exc)});continue
            if not consolidation and (p.name.startswith('.') or p.suffix.lower() in {'.db','.sqlite','.sqlite3','.key','.pem'}):
                excluded.append({"path":rel,"reason":"credentials/database/hidden file"});continue
            if not consolidation and p.suffix.lower() not in ASSETS:
                blocked.append({"path":rel,"reason":"unsupported reference/asset type; select a supported subset or repair manually"});continue
            if _denial(vault,rel):blocked.append({"path":rel,"reason":"no_read"});continue
            if p.stat().st_size > 50_000_000:blocked.append({"path":rel,"reason":"file exceeds 50 MB"});continue
            files.append(rel)
            total_bytes+=info.st_size
            if total_bytes>250_000_000:raise OrganizationError('Select a smaller local scope (at most 250 MB)')
            if len(files)>2000:raise OrganizationError("Select a smaller scope (at most 2,000 files)")
    return sorted(set(files)),excluded,blocked

def _collision(vault, rel):
    cursor=vault
    for index, part in enumerate(PurePosixPath(rel).parts):
        if cursor.is_dir():
            matches=[p for p in cursor.iterdir() if _key(p.name)==_key(part)]
            if matches and (matches[0].name != part or matches[0].is_symlink()):return "case/Unicode/symlink collision"
            if index < len(PurePosixPath(rel).parts)-1 and matches and not matches[0].is_dir():return "file/directory collision"
        cursor=cursor/part
    return "destination exists; no overwrite or merge" if cursor.exists() else None

WIKI = re.compile(r"!?\[\[([^\]\n]+)\]\]")
MARKDOWN = re.compile(r"!?\[[^\]\n]*\]\(([^)\n]+)\)")

def _references(text, source_rel, target_rel, mapping, *, remap, library=False, exact_only=False, old_prefix=None):
    changes,issues=[] ,[]
    replacements=[]
    code_ranges=[(m.start(),m.end()) for pattern in (r"(?ms)^```.*?^```[^\n]*",r"(?ms)^~~~.*?^~~~[^\n]*",r"`[^`\n]+`") for m in re.finditer(pattern,text)]
    for kind,pattern in (("wikilink",WIKI),("relative_link_or_embed",MARKDOWN)):
        for match in pattern.finditer(text):
            if any(start <= match.start() < end for start,end in code_ranges):continue
            raw=match.group(1)
            if kind == "relative_link_or_embed" and (raw.startswith("<") or ' "' in raw or " '" in raw):
                if not library:issues.append({"path":source_rel,"reference":raw,"reason":"complex Markdown target/title requires manual qualification"})
                continue
            locator=raw.split('|',1)[0].split('#',1)[0] if kind=='wikilink' else raw.split(' "',1)[0].strip('<>') .split('#',1)[0]
            locator=unquote(locator)
            if not locator or re.match(r'^(https?://|mailto:|data:)',locator):continue
            if library and re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',locator):continue
            if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',locator):issues.append({"path":source_rel,"reference":raw,"reason":"custom-plugin/external-vault reference"});continue
            options=[]
            if kind=='wikilink':
                candidate=locator.lstrip('/')
                options=[p for p in mapping if p==candidate or p==candidate+'.md']
                if not options and '/' not in candidate and not exact_only:
                    options=[p for p in mapping if Path(p).name==candidate or Path(p).stem==candidate]
            else:
                candidate=posixpath.normpath(posixpath.join(posixpath.dirname(source_rel),locator))
                options=[candidate] if candidate in mapping else []
            if len(options)!=1:
                if exact_only and not candidate.startswith((old_prefix or '')+'/'):continue
                if library:continue
                issues.append({"path":source_rel,"reference":raw,"reason":"unresolved or ambiguous; include the referenced path or repair manually"});continue
            origin=options[0];destination=mapping[origin]
            if library:
                # Canonical Library links/provenance stay logical-root-relative and byte-identical.
                changes.append({"kind":kind,"path":source_rel,"from":origin,"to":destination,"mode":"logical Library mapping; text preserved"});continue
            if kind=='wikilink':
                replacement=destination[:-3] if destination.endswith('.md') else destination
                replacement+=raw[len(raw.split('|',1)[0].split('#',1)[0]):]
            else:
                from urllib.parse import quote
                replacement=quote(posixpath.relpath(destination,posixpath.dirname(target_rel) or '.'),safe="/._-~")
                replacement+=raw[len(raw.split(' "',1)[0].strip('<>').split('#',1)[0]):]
            if replacement != raw:
                changes.append({"kind":kind,"path":source_rel,"from":raw,"to":replacement,"mode":"structural token only"})
                if remap:replacements.append((match.start(1),match.end(1),replacement))
                elif kind=='wikilink':issues.append({"path":source_rel,"reference":raw,"reason":"structural remapping required; explicitly select remap references"})
    for start,end,replacement in sorted(replacements,reverse=True):text=text[:start]+replacement+text[end:]
    return text,changes,issues

class OrganizationService:
    def __init__(self,root,*,profile_context=None):
        self.locations=resolve_locations(root)
        self.library=self.locations.library_root
        self.vault=self.locations.vault_root
        self.profile_context=profile_context

    def preview(self,operation,*,destination='LLM Wiki',source_vault=None,source_roots=None,remap=False,quiesced=False,identity_hint=None):
        if operation=='vault_rename':return self._preview_vault_rename(destination,quiesced=quiesced,identity_hint=identity_hint)
        if operation=='library_reconnect':return self._preview_reconnect(destination,quiesced=quiesced)
        require_runtime(self.library)
        current=resolve_locations(self.vault)
        if current != self.locations:raise OrganizationError("Locations changed; reopen organization setup")
        if pending_organization(self.library):raise OrganizationError('Recover interrupted organization work first')
        if self.locations.library_only:raise OrganizationError("Organization requires an explicit host-side action, outside Library-only maintenance")
        safe_relative(destination)
        source=Path(source_vault).expanduser().resolve() if source_vault else self.vault
        if operation not in {'library_consolidation','library_relocation','notes_copy','notes_move'}:raise OrganizationError("Unknown organization operation")
        consolidation=operation in LIBRARY_OPERATIONS
        old_relative=self.locations.library_relative
        identity=self.locations.library_id or identity_hint or content_sha256(uuid4().hex) if consolidation else None
        retained_ignore=operation=='library_consolidation' and (self.library/'.gitignore').is_file()
        if consolidation:
            self._assert_idle()
            if operation=='library_consolidation' and old_relative!='.':raise OrganizationError('Library is already contained; choose Rename or relocate Library')
            if operation=='library_relocation' and old_relative=='.':raise OrganizationError('Use Reorganize legacy Library files first')
            if old_relative!='.' and (_within(destination,old_relative) or _within(old_relative,destination)):raise OrganizationError('Choose a location outside the configured Library; vault name does not matter')
            if source!=self.vault:raise OrganizationError("Consolidation is a same-vault operation")
            if contained(self.vault,destination).exists():raise OrganizationError("Choose a new empty Library destination")
            manifest=read_json(self.library/'Schema/kit-manifests/v2.json')
            if retained_ignore:
                for entry in manifest.get('entries',[]):
                    if entry['path']=='.gitignore':entry.update(classification='user_owned',merge_policy='preserve',sha256=None)
            root_files={e['path'] for e in manifest.get('entries',[]) if '/' not in e['path'] and (self.vault/e['path']).is_file()}
            roots=sorted([p for p in LIBRARY_FOLDERS if (self.vault/p).is_dir()]+list(root_files)+['.wanderloots-llm-wiki/bootstrap','.wanderloots-llm-wiki/durable'])
            roots=[p for p in roots if (self.vault/p).exists()]
            roots+=sorted(e['path'] for e in manifest.get('entries',[]) if (self.vault/e['path']).is_file() and not e['path'].startswith('.obsidian/') and not any(_within(e['path'],r) for r in roots))
            if operation=='library_relocation':roots=[old_relative]
            if incomplete_transactions(self.library):raise OrganizationError("Recover interrupted Library work first")
        else:
            roots=sorted(set(source_roots or []))
            if not roots:raise OrganizationError("Select explicit source folders or files")
            if operation=='notes_move' and source!=self.vault:raise OrganizationError("Cross-vault source retirement is not supported; use copy/verify/connect")
            if destination.split('/')[0] in LIBRARY_FOLDERS or destination.startswith('.'):raise OrganizationError("Select a human destination outside managed infrastructure")
        denial=_denial(self.vault,destination,mutation=True)
        if denial:raise OrganizationError("Destination is excluded by the current access policy")
        python_sources={(old_relative+'/' if old_relative!='.' else '')+e['path'] for e in manifest.get('entries',[]) if e.get('classification')=='kit_owned' and e['path'].endswith('.py')} if consolidation else set()
        files,excluded,blocked=_inventory(source,roots,consolidation=consolidation,python_sources=python_sources)
        if not quiesced:blocked.append({'path':destination,'reason':'Close writers, pause sync on every device and confirm hydrated local files before applying'})
        ancestor=contained(self.vault,destination)
        while not ancestor.exists():ancestor=ancestor.parent
        if not ancestor.is_dir() or not ancestor.stat().st_mode & 0o222 or not os.access(ancestor,os.W_OK):blocked.append({'path':destination,'reason':'destination is read-only'})
        required_bytes=sum(contained(source,rel).stat().st_size for rel in files)*4+10_000_000
        if shutil.disk_usage(self.vault).free<required_bytes:blocked.append({'path':destination,'reason':'insufficient space for staging, verified destination and recovery reserve'})
        boundary=_git_boundary(self.vault)
        if boundary and consolidation and isinstance(boundary,dict) and not boundary.get('worktree_marker'):
            from .organization_git import consolidation_boundary
            boundary=consolidation_boundary(self.vault,allow_dirty=operation=='library_relocation')
            if operation=='library_relocation':boundary.pop('status_sha256',None)
        if boundary and consolidation and not (isinstance(boundary,dict) and boundary.get('consolidation_supported')):
            blocked.append({'path':'.git','reason':boundary.get('reason','Git/worktree consolidation is outside the qualified subset; preserve the existing checkout and use ordinary in-place upgrades') if isinstance(boundary,dict) else 'Git state could not be verified'})
        mapping={}
        for rel in files:
            suffix=PurePosixPath(rel).relative_to(old_relative).as_posix() if operation=='library_relocation' else rel
            if not consolidation and len(roots)==1 and roots[0]!='.' and contained(source,roots[0]).is_dir():suffix=PurePosixPath(rel).relative_to(roots[0]).as_posix()
            mapping[rel]=destination+'/'+suffix
        if len({_key(p) for p in mapping.values()})!=len(mapping):blocked.append({'path':destination,'reason':'case/Unicode duplicate destinations'})
        records,remaps=[],[]
        installed_asset_hashes={};home_outside=None
        # Finalize the current manifest after every bounded view projection.
        for rel,target in sorted(mapping.items(),key=lambda item:item[0].endswith("Schema/kit-manifests/v2.json")):
            conflict=_collision(self.vault,target)
            if conflict:blocked.append({'path':target,'reason':conflict})
            logical=PurePosixPath(rel).relative_to(old_relative).as_posix() if operation=='library_relocation' else rel
            mutation=operation=='library_relocation' or operation=='notes_move' or consolidation and not (rel.startswith('.wanderloots-llm-wiki/bootstrap/') or rel in {'AGENTS.md','Start Here.md','.gitignore'} or (operation=='library_consolidation' and boundary and rel.startswith('.githooks/')) or '/' not in rel and Path(rel).suffix in {'.command','.sh','.ps1','.bat'})
            denial=_denial(source,rel,mutation=mutation)
            if denial:blocked.append({'path':rel,'reason':denial});continue
            try:original=contained(source,rel).read_bytes()
            except OSError as exc:
                blocked.append({'path':rel,'reason':io_error_reason(exc)});continue
            result=original
            if consolidation:
                classification=_managed_classification(logical,original,manifest)
                if classification:blocked.append({'path':rel,'reason':classification})
            if mutation and (not contained(source,rel).parent.stat().st_mode & 0o222 or not os.access(contained(source,rel).parent,os.W_OK)):blocked.append({'path':rel,'reason':'source directory is read-only'})
            if logical==LOCATION_REL and consolidation:
                result=(json.dumps(location_record(destination,role='library',config=self.locations.obsidian_config_relative,components=self.locations.components,identity=identity),indent=2)+'\n').encode()
                remaps.append({'kind':'Library discovery metadata','path':rel,'from':old_relative,'to':destination})
            elif consolidation and logical in ENTRY_PAGES:
                result=project_entry_links(original,logical,old_relative,destination)
                if result!=original:
                    entry=next((e for e in manifest.get('entries',[]) if e['path']==logical),{})
                    if entry.get('classification')!='kit_owned' or _managed_classification(logical,original,manifest):
                        blocked.append({'path':rel,'reason':'entry links require an unambiguous pristine kit baseline'})
                    else:
                        installed_asset_hashes[logical]=content_sha256(result)
                        if logical=='LLM Wiki Home.md':
                            from .upgrade import _without_home_status
                            body=_without_home_status(result.decode())
                            if body is not None:home_outside=content_sha256(body.encode())
                        remaps.append({'kind':'bounded kit entry links','path':rel,'from':old_relative,'to':destination})
            elif Path(rel).suffix=='.md' and not rel.startswith('Raw/'):
                try:
                    rendered,changes,issues=_references(original.decode('utf-8'),rel,target,mapping,remap=remap,library=consolidation)
                    result=rendered.encode();remaps+=changes;blocked+=issues
                except UnicodeDecodeError:blocked.append({'path':rel,'reason':'Markdown is not UTF-8'})
            elif consolidation and Path(rel).suffix=='.base':
                value=original.decode('utf-8')
                result=remap_library_base(value,old_relative,destination).encode()
                if result!=original:remaps.append({'kind':'base_folder_filter','path':rel,'from':old_relative,'to':destination})
                installed_asset_hashes[logical]=content_sha256(result)
            elif consolidation and logical=='Schema/kit-manifests/v2.json':
                result=_mapped_manifest(original,installed_asset_hashes,home_outside,user_owned_ignore=retained_ignore)
                remaps.append({'kind':'current_installed_asset_hashes','path':rel,'hashes':dict(installed_asset_hashes),'historical_manifests_changed':False})
            record={'source':rel,'target':target,'source_sha256':content_sha256(original),'result_sha256':content_sha256(result),'bytes':len(original),'result_bytes':len(result),'delete_source':mutation}
            if consolidation and os.name != "nt":
                mode = file_mode(contained(source, rel))
                if mode is None:
                    blocked.append({"path": rel, "reason": "file disappeared during preview"})
                elif logical.startswith(("Raw/", "Review/", "Wiki/")) or Path(logical).suffix in {".command", ".sh"} or (logical.startswith("scripts/") and mode & 0o111):
                    if mode & 0o7000:
                        blocked.append({"path": rel, "reason": "special file permissions require manual preservation"})
                    else:
                        record["source_mode"] = mode
                        if logical in {"Launch Decision Studio.command", "Launch Decision Studio.sh"} and not mode & stat.S_IXUSR:
                            if any(entry.get("path") == logical and entry.get("classification") == "kit_owned"
                                   and entry.get("sha256") == record["source_sha256"] for entry in manifest.get("entries", [])):
                                record["destination_mode"] = mode | stat.S_IXUSR
            records.append(record)
        plan={'operation':operation,'source_vault':str(source),'target_vault':str(self.vault),'library_root':str(self.library),'old_library_relative':old_relative,'library_id':identity,'destination':destination,'source_roots':roots,'remap_references':remap,'quiesced':quiesced,'required_free_bytes':required_bytes,'git_boundary':boundary,'records':records,'path_mappings':mapping,'structural_reference_changes':remaps,'installed_asset_hashes':installed_asset_hashes,'installed_home_outside_status_sha256':home_outside,'blocked':blocked,'excluded':excluded,'source_preserved':operation=='notes_copy','semantic_changes':False,'metadata_normalization':False,'authorship_asserted':False,'model_calls':0,'memory_calls':0,'unscanned_external_references':['Human inbound links outside selected scope','Dataview/custom Bases/Canvas/bookmarks','Publishing paths and external launchers/schedulers','Native Obsidian and custom-plugin behavior'],'operating_conditions':'Local hydrated files only; close writers and pause sync on all devices. No distributed lock, sync control, cloud hydration or concurrent-writer guarantee.','safe_to_apply':bool(records) and not blocked}
        if retained_ignore:
            plan['retained_host_files']=[{'path':'.gitignore','sha256':file_sha256(self.library/'.gitignore'),'behavior':'retain host bytes and copy unchanged into component; user-owned in installed manifest'}]
        if consolidation:
            config=self.locations.obsidian_config/'templates.json'
            if config.is_file():
                value=read_json(config)
                old_templates=('_templates' if old_relative=='.' else old_relative+'/_templates')
                if value.get('folder')==old_templates:
                    plan['host_configuration_change']={'path':config.relative_to(self.vault).as_posix(),'base_sha256':file_sha256(config),'from':old_templates,'to':destination+'/_templates'}
                elif value.get('folder'):plan['untouched_templates_folder']=value['folder']
        if consolidation:
            from .locations import vault_launcher
            plan['vault_launchers']=[{'path':rel,'base_sha256':file_sha256(contained(self.vault,rel)),'result_sha256':content_sha256(vault_launcher(Path(rel).name))} for rel in ('scripts/librarian_tool.py','scripts/wiki_tool.py','scripts/librarian_rail.py') if operation=='library_consolidation' and rel in mapping]
            plan['empty_source_directories_retained']=True
            plan['source_directory_proof_version']=1
            plan['source_directory_proof'],plan['source_directory_exclusions']=self._source_directory_proof(plan)
        if consolidation:
            audit,issues=self._dependency_audit(contained(self.vault,destination),self.vault)
            plan['dependency_audit']=audit;plan['blocked'].extend(issues)
            for row in audit:
                for update in row.get('declared_updates',[]):
                    before,after=update.get('before'),update.get('after')
                    if update['field']!='terminal.cwd' or not before or before==after:continue
                    try:
                        Path(before).relative_to(self.library)
                        destination_cwd=Path(after).relative_to(self.vault).as_posix()
                    except ValueError:continue
                    if not any(record['target'].startswith(destination_cwd+'/') for record in records):
                        plan['blocked'].append({'path':before,'reason':'Selected profile cwd would be absent after this file-based move (empty directories are not copied). Choose a supported nonempty cwd or the LLM Wiki root before moving; preview again.'})
            if plan['blocked']:plan['safe_to_apply']=False
            if ancestor.stat().st_dev!=self.library.stat().st_dev:
                plan['blocked'].append({'path':destination,'reason':'Cross-filesystem Library moves are unsupported'})
                plan['safe_to_apply']=False
        plan=self._seal_plan(plan)
        return plan

    def _assert_idle(self, *, check_claims=True):
        if check_claims:
            from .paths import locks_root
            for root in {self.vault, self.library}:
                for name in ("scheduled-dispatch", "semantic-validation", "preflight", "apply", "product-update", "review-cases", "review-projection"):
                    claim = locks_root(root) / (name + ".claim")
                    if claim.exists() or claim.is_symlink():
                        raise OrganizationError("Active or unverified work claim; finish/recover it before changing locations: " + name)
        if incomplete_transactions(self.library) or incomplete_transactions(self.vault) or pending_organization(self.library):
            raise OrganizationError("Finish or recover active Library work before changing locations")

    def _dependency_audit(self, new_library, new_vault):
        rows = [
            {"consumer": "Canonical CLI, root launchers and registered locations", "status": "relative", "action": "Reopen Studio from the destination launcher; explicit root and file-relative entrypoints retain the same Library identity."},
            {"consumer": "Wiki/Raw provenance, Review, receipts and configured relative collection paths", "status": "relative", "action": "Preserve logical paths and bytes; only the existing declared entry links/location records are projected."},
            {"consumer": "Managed automation", "status": "relative", "action": "Managed dispatch/validation/transaction locks must be idle. Restart from the destination; inherited process cwd/env cannot be refreshed in a running job."},
            {"consumer": "External scripts, cron, shortcuts, publishing and Docker mounts", "status": "unsupported", "action": "Review external absolute paths before moving. This operation does not search or rewrite external configuration."},
        ]
        blocked = []
        context = self.profile_context() if callable(self.profile_context) else self.profile_context
        if context is None:
            rows.append({"consumer": "Librarian profile", "status": "not_assessed", "action": "No profile was inspected by this CLI. Reopen Studio and review its connection before using that profile."})
        elif context.get("unverified"):
            blocked.append({"path": "Librarian profile", "reason": "The selected profile path configuration could not be verified; resolve its diagnostic before moving."})
        elif context.get("present") and context.get("root") == str(self.library):
            stamp = {key: context.get(key) for key in ("profile_environment_sha256", "profile_config_sha256")}
            rows.append({"consumer": "Selected Librarian root, vault variables and skills.external_dirs", "status": "reviewed_reconnect_required", "old": str(self.library), "new": str(new_library), "old_vault": str(self.vault), "new_vault": str(new_vault), "profile_state": stamp,
                         "action": "After the move, close/reopen Studio and explicitly confirm this same profile's old/new connection. Only the three binding variables, the managed skill entry and a literal local cwd may change; other configuration stays intact."})
            from wanderloots_expansions.profile_connection import remap_current_paths, SKILL, KEYS
            values={'terminal.cwd':context.get('cwd'),'terminal.backend':context.get('backend')}
            try:mapped=remap_current_paths(values,{'old_root':str(self.library),'root':str(new_library),'old_vault':str(self.vault),'vault':str(new_vault)})
            except ValueError as exc:
                mapped=values;blocked.append({'path':'Selected profile cwd','reason':str(exc)})
            bindings=context.get('bindings') or {'LLM_WIKI_ROOT':context.get('root'),'LLM_WIKI_VAULT_PATH':context.get('vault'),'OBSIDIAN_VAULT_PATH':context.get('vault')}
            updates=[{'field':key,'before':bindings.get(key),'after':str(new_library) if key=='LLM_WIKI_ROOT' else str(new_vault),'when':'explicit profile reconnect'} for key in KEYS]
            old_skill=str(self.library/SKILL);new_skill=str(new_library/SKILL)
            skills=context.get('skill_paths') or []
            next_skills=[value for value in skills if value!=old_skill]
            if new_skill not in next_skills:next_skills.append(new_skill)
            updates.extend([{'field':'skills.external_dirs','before':skills,'after':next_skills,'when':'explicit profile reconnect'},
                            {'field':'terminal.cwd','before':context.get('cwd'),'after':mapped.get('terminal.cwd'),'when':'explicit profile reconnect; unsupported/unrelated values preserved'}])
            rows[-1]['declared_updates']=updates
            external=[value for value in skills if value!=old_skill]
            if external:rows.append({'consumer':'Other external skill directories','status':'preserved_external','paths':external,'action':'Not inspected or rewritten; review availability independently.'})
            if isinstance(context.get('cwd'),str) and context['cwd'] and mapped.get('terminal.cwd')==context['cwd'] and not Path(context['cwd']).is_absolute():
                rows.append({'consumer':'Relative/custom profile cwd','status':'unknown','action':'Relative/custom cwd semantics are not remapped or verified. Review this dependency manually before moving.'})
            if context.get("backend") not in {None,'local'}:
                blocked.append({"path": "Selected Librarian remote / Docker connection", "reason": "Stop and separately review the selected remote or Docker mount/cwd mapping before this move. Updating a profile path alone cannot move a running mount; this action will not change the backend or guess its mapping."})
            else:
                rows.append({"consumer": "Selected profile local cwd", "status": "updated_on_reconnect", "action": "A literal cwd under the former inner/outer root is mapped only during the separately reviewed connection. Unrelated cwd/preferences remain unchanged."})
        elif context.get('present') and any(
                isinstance(value,str) and (value==str(self.library) or value.startswith(str(self.library)+os.sep) or value==str(self.vault) or value.startswith(str(self.vault)+os.sep))
                for value in [context.get('cwd'),context.get('vault'),*(context.get('skill_paths') or [])]):
            blocked.append({'path':'Selected Librarian path configuration','reason':'This profile has Library path consumers without a matching persistent root. Review its explicit connection before moving; another root will not be silently replaced.'})
        elif context.get("present") and context.get("root"):
            rows.append({"consumer": "Profile connected to another Library", "status": "preserved", "action": "Its connection is outside this move. Do not silently select this Library instead."})
        else:
            rows.append({"consumer": "Librarian profile", "status": "not_connected", "action": "Confirm the final locations in the existing installation/connection preview after reopening Studio."})
        return rows, blocked

    @staticmethod
    def _protected_cleanup_path(relative):
        return relative in {'','.'} or any(part.casefold() in {'.git','human','.wanderloots-llm-wiki'} or part.casefold().startswith('.obsidian') for part in PurePosixPath(relative).parts)

    def _source_directory_proof(self,plan):
        paths=set();old=plan['old_library_relative']
        for row in plan['records']:
            if not row['delete_source']:continue
            parent=PurePosixPath(row['source']).parent
            while parent.as_posix()!='.':
                relative=parent.as_posix()
                if old!='.' and not _within(relative,old):break
                if not self._protected_cleanup_path(relative):paths.add(relative)
                if relative==old:break
                parent=parent.parent
        if len(paths)>5000:return [],[{'path':old,'reason':'Directory proof exceeds the bounded cleanup scope; retain directories'}]
        proof=[];excluded=[]
        for rel in sorted(paths):
            try:
                meta=directory_metadata(contained(self.vault,rel))
                if not meta or not all(meta['identity'][:2]):raise OrganizationError('Ordinary directory identity could not be proven')
                logical=PurePosixPath(rel).relative_to(old).as_posix() if old!='.' else rel
                proof.append({'path':rel,'logical':logical,'metadata':meta})
            except (OSError,ValueError,RuntimeError) as exc:excluded.append({'path':rel,'reason':str(exc)})
        return proof,excluded

    def _cleanup_restorations(self,migration_id,proof):
        permitted={row['path']:[row['metadata']] for row in proof};refs=[]
        states=sorted(contained(self.vault,CONTROL).glob('*.json'))
        if len(states)>2000:raise OrganizationError('Cleanup journal scope exceeds the bounded review; retain directories')
        for path in states:
            state=read_json(path);plan=state.get('plan',{})
            if plan.get('operation')!='migration_cleanup' or plan.get('mapping_plan_id')!=migration_id or state.get('phase') not in {'recovered','rolled_back'}:continue
            if plan.get('plan_id')!=content_sha256({key:value for key,value in plan.items() if key!='plan_id'}):raise RecoveryConflict('Cleanup restoration plan changed')
            undo=state['phase']=='rolled_back';run=state.get('rollback_run_id') if undo else state.get('run_id');receipt_id=state.get('rollback_receipt_id') if undo else state.get('receipt_id')
            if not run or not receipt_id:raise RecoveryConflict('Cleanup restoration has incomplete receipt identity')
            receipt=read_json(receipt_path(self.library,receipt_id));checkpoint=read_json(checkpoint_path(self.vault,run))
            if (receipt.get('content_sha256')!=content_sha256({key:value for key,value in receipt.items() if key!='content_sha256'})
                    or receipt.get('run_id')!=run or receipt.get('operation',{}).get('plan_id')!=plan['plan_id']
                    or receipt.get('verdict')!=('pass' if undo else 'failed')
                    or checkpoint.get('phase')!=('finalized' if undo else 'recovered')
                    or receipt.get('transaction',{}).get('transaction_id')!=checkpoint.get('transaction_id')):
                raise RecoveryConflict('Cleanup restoration terminal proof changed; retain directories')
            refs.append({'receipt_id':receipt_id,'sha256':receipt['content_sha256']})
            for row in checkpoint.get('changes',[]):
                meta=row.get('directory_result_metadata') if undo else row.get('directory_recovery_metadata')
                originals=permitted.get(row['path'])
                if meta and originals and all(meta[key]==originals[0][key] for key in ('mode','uid','gid')):originals.append(meta)
        return permitted,refs

    def preview_cleanup(self,migration_plan_id,*,quiesced=False):
        """Only proven directories emptied by one completed migration; no vault scan."""
        require_runtime(self.library);self._assert_idle()
        original=self._state(migration_plan_id);migration=original['plan']
        if (migration['operation'] not in {'library_consolidation','library_relocation'} or original['phase']!='finalized'
                or migration.get('library_id')!=self.locations.library_id or migration['destination']!=self.locations.library_relative):
            raise OrganizationError('Cleanup requires the exact completed current Library migration')
        if read_json(contained(self.vault,CONTROL+'/current.json')).get('plan_id')!=migration_plan_id:
            raise OrganizationError('A later location mapping supersedes this migration; preserve its directories')
        receipt=read_json(receipt_path(self.library,original['receipt_id']))
        checkpoint=read_json(checkpoint_path(self.vault,original['run_id']))
        if (not receipt or receipt.get('content_sha256')!=content_sha256({k:v for k,v in receipt.items() if k!='content_sha256'})
                or receipt.get('verdict')!='pass' or receipt.get('operation',{}).get('plan_id')!=migration_plan_id
                or checkpoint.get('phase')!='finalized' or receipt.get('transaction',{}).get('transaction_id')!=checkpoint.get('transaction_id')):
            raise OrganizationError('The migration terminal receipt/checkpoint could not be verified')
        blocked=[];excluded=[];records=[];restoration_refs=[]
        if not quiesced:blocked.append({'path':migration_plan_id,'reason':'Close writers, pause sync and explicitly review this separate empty-directory cleanup'})
        if migration.get('source_directory_proof_version')!=1:
            blocked.append({'path':migration_plan_id,'reason':'This older migration has no proof tying the directories to its move. Keep its folders; this tool will not guess which ones are safe to remove.'})
        else:
            policy=load_effective_policy(self.library);protected=[self.locations.library_relative,self.locations.obsidian_config_relative,*self.locations.components.values(),'Human']
            config_rel=self.locations.obsidian_config_relative+'/templates.json'
            if _policy_denial(policy,config_rel):blocked.append({'path':config_rel,'reason':'Template configuration is excluded; its directory dependencies cannot be verified'})
            else:
                config=contained(self.vault,config_rel)
                if config.is_file():
                    _require_hydrated(config);folder=read_json(config).get('folder')
                    if folder:safe_relative(folder);protected.append(folder)
            for key in ('garden_roots','garden_home','garden_creation_root','molecular_zettelkasten_root','librarian_human_authoring_paths','librarian_no_read_paths','librarian_no_write_paths'):
                values=policy['user_settings'].get(key,[])
                values=values if isinstance(values,list) else [values]
                for value in values:
                    if isinstance(value,str) and value and value not in {'inherit','off'}:
                        try:protected.append(self.locations.note_relative(value))
                        except ValueError:blocked.append({'path':key,'reason':'Custom configured directory dependency is unverified'})
            context=self.profile_context() if callable(self.profile_context) else self.profile_context
            if context and context.get('unverified'):blocked.append({'path':'Selected profile','reason':'Directory dependencies could not be verified; reconnect/check the selected profile first'})
            if context and context.get('present'):
                if context.get('root')!=str(self.library):blocked.append({'path':'Selected profile','reason':'Review the current Library connection before cleanup; a stale profile may still require the source directories'})
                for value in [context.get('root'),context.get('vault'),context.get('cwd'),*(context.get('skill_paths') or [])]:
                    if isinstance(value,str) and value:
                        try:
                            relative=Path(value).relative_to(self.vault).as_posix()
                            if relative!='.':protected.append(relative)
                        except ValueError:pass
            proof=migration.get('source_directory_proof',[])
            if len(proof)>5000:raise OrganizationError('Cleanup proof exceeds its bounded migration scope')
            inactive=[]
            if policy['user_settings'].get('molecular_zettelkasten','off')=='off':
                mz=policy['user_settings'].get('molecular_zettelkasten_root','inherit')
                mz='Wiki/Molecular-Zettelkasten' if mz=='inherit' else mz
                inactive=[row['logical'] for row in proof if _within(row['logical'],mz)]
            permitted,restoration_refs=self._cleanup_restorations(migration_plan_id,proof)
            selected=set()
            for row in sorted(proof,key=lambda row:(-len(PurePosixPath(row['path']).parts),row['path'])):
                rel=row['path'];reason=None
                if (self._protected_cleanup_path(rel) or any(_within(rel,value) or _within(value,rel) for value in protected)
                        or any(_within(row['logical'],value) or _within(value,row['logical']) for value in inactive)):
                    reason='Protected or declared directory dependency; retained without inspection'
                elif any(_within(item['path'],rel) for item in migration.get('excluded',[])):reason='The migration retained private/custom entries here; preserve their directory ancestry'
                elif _policy_denial(policy,rel,mutation=True):reason='Directory is protected by current access policy'
                if reason:excluded.append({'path':rel,'reason':reason});continue
                target=contained(self.vault,rel)
                try:
                    meta=directory_metadata(target)
                    if meta is None:excluded.append({'path':rel,'reason':'Already absent; not a cleanup action'});continue
                    if meta not in permitted[row['path']]:excluded.append({'path':rel,'reason':'Directory identity/metadata changed; ownership is not proven'});continue
                    if any(child.relative_to(self.vault).as_posix() not in selected for child in target.iterdir()):
                        excluded.append({'path':rel,'reason':'Contains hidden/custom/new entries or retained directories'});continue
                    records.append({'path':rel,'base_sha256':directory_sha256(target),'directory_metadata':meta})
                    selected.add(rel)
                except (OSError,ValueError,RuntimeError) as exc:excluded.append({'path':rel,'reason':str(exc)})
        if not records and not blocked:blocked.append({'path':migration_plan_id,'reason':'No proven empty source directories are eligible; all folders are retained'})
        plan={'operation':'migration_cleanup','target_vault':str(self.vault),'source_vault':str(self.vault),'library_root':str(self.library),
            'library_id':self.locations.library_id,'destination':self.locations.library_relative,'old_library_relative':self.locations.library_relative,
            'mapping_plan_id':migration_plan_id,'migration_receipt_sha256':receipt['content_sha256'],'directory_restoration_receipts':restoration_refs,'source_roots':[],
            'records':[],'configuration_records':[],'directory_records':records,'path_mappings':{},'blocked':blocked,'excluded':excluded,
            'quiesced':quiesced,'source_preserved':True,'semantic_changes':False,'model_calls':0,'memory_calls':0,
            'operating_conditions':'Separate confirmation; only proven empty directories from this migration. Hidden/user files, unknown ownership, mounts and declared dependencies stay. No recursive pruning.',
            'profile_scope':'Selected profile only; external automation/custom dependencies are not scanned. Review exact paths before approving.',
            'safe_to_apply':bool(records) and not blocked}
        return self._seal_plan(plan)

    @staticmethod
    def _directory_identity(path):
        info = path.stat()
        if path.is_symlink() or not path.is_dir() or (hasattr(path, "is_junction") and path.is_junction()):
            raise OrganizationError("Rename requires an ordinary owned directory, not a symlink/junction")
        if hasattr(os, "geteuid") and info.st_uid != os.geteuid():
            raise OrganizationError("The outer Library must be owned by the current user")
        return [info.st_dev, info.st_ino, info.st_uid]

    def _preview_vault_rename(self, destination, *, quiesced=False, identity_hint=None, check_claims=True):
        require_runtime(self.library)
        if self.locations.library_only:
            raise OrganizationError("Outer Library naming requires the host-side vault view")
        safe_relative(destination)
        if len(PurePosixPath(destination).parts) != 1:
            raise OrganizationError("Outer Library rename stays in the same parent; cross-filesystem relocation is unsupported")
        if unicodedata.normalize("NFC", destination).casefold() == unicodedata.normalize("NFC", self.vault.name).casefold():
            raise OrganizationError("Choose a different name; case-only/normalization-only renames are unsupported")
        self._assert_idle(check_claims=check_claims)
        parent = self.vault.parent
        source_identity = self._directory_identity(self.vault)
        parent_identity = self._directory_identity(parent)
        target = parent / destination
        blocked = []
        for path in (self.vault,self.vault.parent,self.library):
            problem=path_io_problem(path,writing=True)
            if problem:blocked.append({'path':str(path),'reason':problem})
        if not quiesced:
            blocked.append({"path": str(self.vault), "reason": "Close Obsidian, Librarian/other Studio windows and writers, pause sync, and review the reconnect actions first."})
        if target.exists() or target.is_symlink() or any(_key(child.name)==_key(destination) for child in parent.iterdir()):
            blocked.append({"path": str(target), "reason": "The destination already exists; no folders may be merged or overwritten."})
        if source_identity[0] != parent_identity[0]:
            blocked.append({"path": str(self.vault), "reason": "A mount-point/cross-filesystem rename is unsupported."})
        boundary = None
        if _git_boundary(self.vault):
            from .organization_git import consolidation_boundary
            boundary = consolidation_boundary(self.vault, allow_dirty=True)
            # A directory-only rename preserves live worktree bytes. Protect
            # Git identity/HEAD/index; its own transient lock files must not
            # invalidate the reviewed plan's untracked-status hash.
            boundary.pop('status_sha256',None)
            if not boundary.get("consolidation_supported"):
                blocked.append({"path": ".git", "reason": boundary.get("reason", "Standalone Git identity could not be verified")})
        identity = self.locations.library_id or identity_hint or content_sha256(uuid4().hex)
        new_library = target if self.locations.library_relative == "." else target / self.locations.library_relative
        records = []
        for role, relative in (("vault", LOCATION_REL), ("library", self.locations.library_relative + "/" + LOCATION_REL)):
            if role == "library" and self.locations.library_relative == ".":
                continue
            payload = json.dumps(location_record(self.locations.library_relative, role=role,
                config=self.locations.obsidian_config_relative, components=self.locations.components, identity=identity), indent=2) + "\n"
            records.append({"path": relative, "base_sha256": file_sha256(contained(self.vault, relative)), "result_sha256": content_sha256(payload.encode()), "content": payload})
        audit, issues = self._dependency_audit(new_library, target)
        blocked.extend(issues)
        plan = {"operation": "vault_rename", "source_vault": str(self.vault), "target_vault": str(self.vault),
                "library_root": str(self.library), "old_library_relative": self.locations.library_relative,
                "library_id": identity, "destination": destination, "renamed_vault": str(target),
                "renamed_library_root": str(new_library), "directory_identity": source_identity,
                "parent_identity": parent_identity, "quiesced": quiesced, "git_boundary": boundary,
                "source_roots": [], "records": [], "configuration_records": records,
                "path_mappings": {str(self.vault): str(target)}, "dependency_audit": audit,
                "blocked": blocked, "safe_to_apply": not blocked, "source_preserved": True,
                "semantic_changes": False, "authorship_asserted": False, "model_calls": 0, "memory_calls": 0,
                "operating_conditions": "Same-parent atomic directory rename only. Closed writers/paused sync are required; managed locks are checked. Open Windows handles can refuse the move. Close/reopen Studio and Obsidian at the new location; external paths are not rewritten."}
        return self._seal_plan(plan)

    def _rename_boundary(self, plan):
        boundary = plan.get("git_boundary")
        if boundary and plan.get("operation") == "vault_rename" and str(self.vault) == plan.get("renamed_vault"):
            boundary = {**boundary, "root": str(self.vault), "protected": {**boundary.get("protected", {}), "gitdir": str(self.vault / ".git")}}
        return boundary

    def _apply_vault_rename(self, plan, *, fail_after_phase=None):
        existing = read_json(self._control(plan.get("plan_id")))
        if existing:
            state = self._state(plan["plan_id"])
            if state["plan"] != plan:
                raise OrganizationError("Saved rename differs from this reviewed plan")
            if state.get("phase") == "finalized":
                return state
            raise OrganizationError("Recover the original rename before previewing another attempt")
        with file_lock(self.vault, "organization", blocking=False), file_lock(self.library, "scheduled-dispatch", blocking=False), file_lock(self.library, "semantic-validation", blocking=False):
            fresh = self._preview_vault_rename(plan["destination"], quiesced=plan["quiesced"], identity_hint=plan["library_id"], check_claims=False)
            if not fresh['safe_to_apply']:
                raise OrganizationError('Move is blocked: '+ '; '.join(row['reason'] for row in fresh['blocked'][:3]))
            if fresh != plan:
                raise OrganizationError("Outer Library name, identity, profile or destination changed; preview again")
            recorder = RunRecorder.start(self.library, "vault_rename", scope={"eligible_inputs": [], "explicit_exclusions": ["Human note bodies and unrelated integrations"], "targets": [r["path"] for r in plan["configuration_records"]]}, host_context={"model_egress": {"sent": False}})
            state = {"plan": plan, "run_id": recorder.run_id, "receipt_id": recorder.run["receipt_id"],
                     "record_root": self.locations.library_relative, "phase": "prepared",
                     "previous_mapping_plan_id": read_json(contained(self.vault, CONTROL + "/current.json")).get("plan_id")}
            atomic_write_json(self._control(plan["plan_id"]), state)
            atomic_write_json(self.library / ACTIVE, {"plan_id": plan["plan_id"], "phase": "prepared"})
            changes = [{"operation": "create" if row["base_sha256"] is None else "replace", "path": row["path"], "base_sha256": row["base_sha256"], "content": row["content"]} for row in plan["configuration_records"]]
            apply_transaction(self.vault, recorder.run_id, changes, blocking=False, allowed_paths=[r["path"] for r in changes], defer_finalize=True, fail_after_phase=fail_after_phase if fail_after_phase not in {"before_rename", "after_rename"} else None)
        # No open Library lock handles cross the Windows directory rename. The
        # durable active marker prevents cooperating jobs from starting now.
        if fail_after_phase == "before_rename":
            from .transactions import InjectedCrash
            raise InjectedCrash("injected before outer directory rename")
        self._perform_directory_rename(plan, reverse=False)
        relocated = OrganizationService(Path(plan["renamed_library_root"]), profile_context=self.profile_context)
        if fail_after_phase == "after_rename":
            from .transactions import InjectedCrash
            raise InjectedCrash("injected after outer directory rename")
        return relocated._finish_vault_rename(state)

    def _perform_directory_rename(self, plan, *, reverse):
        source = Path(plan["renamed_vault"] if reverse else plan["target_vault"])
        target = Path(plan["target_vault"] if reverse else plan["renamed_vault"])
        if source.parent != target.parent or self._directory_identity(source) != plan["directory_identity"] or self._directory_identity(source.parent) != plan["parent_identity"]:
            raise RecoveryConflict("Outer rename identity/parent changed; nothing was moved")
        if target.exists() or target.is_symlink() or any(_key(child.name)==_key(target.name) for child in source.parent.iterdir()):
            raise RecoveryConflict("Outer rename destination is occupied; nothing was overwritten")
        from .organization_git import assert_protected_git
        assert_protected_git(source, {**plan["git_boundary"], "protected": {**plan["git_boundary"]["protected"], "gitdir": str(source / ".git")}} if plan.get("git_boundary") else None)
        cwd = Path.cwd()
        inside = cwd == source or source in cwd.parents
        if inside:
            os.chdir(source.parent)
        try:
            os.rename(source, target)
        finally:
            if inside:
                replacement = target / cwd.relative_to(source)
                os.chdir(replacement if replacement.is_dir() else source if source.is_dir() else target.parent)

    def _finish_vault_rename(self, state):
        plan = state["plan"]
        if str(self.vault) != plan["renamed_vault"] or Path(plan["target_vault"]).exists() or self._directory_identity(self.vault) != plan["directory_identity"]:
            raise RecoveryConflict("Cannot prove the exact outer rename destination; preserve the journal")
        from .organization_git import assert_protected_git
        try:assert_protected_git(self.vault,self._rename_boundary(plan))
        except ValueError as exc:raise RecoveryConflict(str(exc)) from exc
        checkpoint = read_json(checkpoint_path(self.vault, state["run_id"]))
        expected = {r['path']: r for r in plan['configuration_records']}
        if (checkpoint.get('run_id') != state['run_id']
                or checkpoint.get('phase') not in {'backup_recorded', 'finalized'}
                or len(checkpoint.get('changes', [])) != len(expected)
                or {r['path'] for r in checkpoint['changes']} != set(expected)
                or any(r.get('base_sha256') != expected[r['path']]['base_sha256']
                       or r.get('result_sha256') != expected[r['path']]['result_sha256']
                       for r in checkpoint['changes'])):
            raise RecoveryConflict('Outer rename checkpoint differs from its exact location intent')
        for row in checkpoint.get("changes", []):
            if file_sha256(contained(self.vault, row["path"])) != row["result_sha256"]:
                raise RecoveryConflict("Later location metadata edit blocks rename completion")
        receipt = read_json(receipt_path(self.library, state["receipt_id"]))
        if receipt and (receipt.get('content_sha256') != content_sha256({k:v for k,v in receipt.items() if k!='content_sha256'})
                or receipt.get('run_id') != state['run_id'] or receipt.get('verdict') != 'pass'
                or receipt.get('operation',{}).get('plan_id') != plan['plan_id']):
            raise RecoveryConflict('Outer rename terminal receipt changed; preserve it for review')
        if not receipt:
            run = read_json(self.library / ".wanderloots-llm-wiki/runtime/runs" / state["run_id"] / "run.json")
            receipt = RunRecorder(self.library, run).finalize("pass", ["ORGANIZATION_APPLIED"], affected_paths=[r["path"] for r in checkpoint["changes"]], transaction={**checkpoint, "phase": "finalized"}, operation={"type": "vault_rename", "plan_id": plan["plan_id"], "old_vault": plan["target_vault"], "new_vault": plan["renamed_vault"], "semantic_changes": False})
        _index_receipt_once(self.library, receipt)
        finalize_transaction(self.vault, state["run_id"])
        state.update(phase="finalized", receipt_ref=str(receipt_path(self.library, receipt["receipt_id"])),
                     restart_required=True, connect_ready=str(self.library), renamed_vault=str(self.vault),
                     current_vault=str(self.vault),
                     connection_pending=any(r["status"] == "reviewed_reconnect_required" for r in plan["dependency_audit"]))
        atomic_write_json(self._control(plan["plan_id"]), state)
        (self.library / ACTIVE).unlink(missing_ok=True)
        return state

    def _recover_vault_rename(self, state):
        if state.get("phase") in {"finalized", "rolled_back", "recovered"}:
            return state
        if state.get("rename_rollback"):
            return self._rollback_vault_rename(state, quiesced=True)
        if str(self.vault) == state["plan"]["renamed_vault"]:
            return self._finish_vault_rename(state)
        if self._directory_identity(self.vault) != state["plan"]["directory_identity"]:
            raise RecoveryConflict("The original outer directory was replaced; preserve the journal")
        checkpoint=read_json(checkpoint_path(self.vault,state['run_id']))
        if checkpoint:
            recover_transaction(self.vault, state["run_id"])
        else:
            # prepare_transaction writes no target bytes before its checkpoint.
            # An interrupted staging/checkpoint write can still leave the
            # organization journal. Prove every location is its original base.
            for row in state['plan']['configuration_records']:
                if file_sha256(contained(self.vault,row['path']))!=row['base_sha256']:
                    raise RecoveryConflict('Location changed without a transaction checkpoint; preserve the original failure')
        run = read_json(self.library / ".wanderloots-llm-wiki/runtime/runs" / state["run_id"] / "run.json")
        receipt = RunRecorder(self.library, run).finalize("failed", ["ORGANIZATION_RECOVERED"], transaction=read_json(checkpoint_path(self.vault, state["run_id"])) or None, operation={"type": "organization_recovery", "plan_id": state["plan"]["plan_id"], "rolled_back_attempt": False,'unstarted_transaction':not bool(checkpoint)})
        _index_receipt_once(self.library, receipt)
        state["phase"] = "recovered"
        atomic_write_json(self._control(state["plan"]["plan_id"]), state)
        (self.library / ACTIVE).unlink(missing_ok=True)
        return state

    def _rollback_vault_rename(self, state, *, quiesced=False):
        if state.get("phase") == "rolled_back":
            return state
        if not quiesced:
            raise OrganizationError("Close writers and confirm quiescence again before undoing an outer Library name")
        if state.get("phase") not in {"finalized", "rollback_prepared"}:
            raise OrganizationError("Recover the interrupted rename before undoing it")
        if state.get('phase')=='finalized':self._assert_idle()
        plan = state["plan"]
        checkpoint = read_json(checkpoint_path(self.vault, state["run_id"]))
        for row in checkpoint.get("changes", []):
            if file_sha256(contained(self.vault, row["path"])) != row["result_sha256"]:
                raise RecoveryConflict("A later location edit blocks name rollback")
        with file_lock(self.vault, "organization", blocking=False), file_lock(self.library, "scheduled-dispatch", blocking=False), file_lock(self.library, "semantic-validation", blocking=False):
            state.update(phase="rollback_prepared", rename_rollback=True)
            atomic_write_json(self._control(plan["plan_id"]), state)
            atomic_write_json(self.library / ACTIVE, {"plan_id": plan["plan_id"], "phase": "rollback_prepared"})
        if str(self.vault) != plan["target_vault"]:
            self._perform_directory_rename(plan, reverse=True)
        restored = OrganizationService(Path(plan["library_root"]), profile_context=self.profile_context)
        with file_lock(restored.vault, "organization", blocking=False), file_lock(restored.library, "scheduled-dispatch", blocking=False), file_lock(restored.library, "semantic-validation", blocking=False):
            state["phase"] = "finalized"
            atomic_write_json(restored._control(plan["plan_id"]), state)
            (restored.library / ACTIVE).unlink(missing_ok=True)
            result=restored._rollback(plan["plan_id"])
            result.update(current_vault=str(restored.vault),connect_ready=str(restored.library),restart_required=True)
            atomic_write_json(restored._control(plan['plan_id']),result)
            return result

    def _preview_reconnect(self,destination,*,quiesced=False):
        return self._reconnect_plan(destination,quiesced=quiesced)[0]

    def _reconnect_plan(self,destination,*,quiesced=False):
        from .locations import Locations
        safe_relative(destination)
        if self.locations.library_only:raise OrganizationError('Reconnect is a host-side operation')
        old=self.locations.library_relative
        if old=='.' or not self.locations.library_id:raise OrganizationError('No registered contained Library identity. Restore the previous location and use a reviewed relocation first.')
        if _within(destination,old) or _within(old,destination):raise OrganizationError('Choose a location outside the configured Library')
        for component in self.locations.components.values():
            if _within(destination,component) or _within(component,destination):raise OrganizationError('Selected Library overlaps a registered human component')
        if (self.library/'Schema').is_dir():raise OrganizationError('Original Library still exists; reconnect is ambiguous. Use a distinct relocation plan.')
        selected=contained(self.vault,destination)
        marker_path=contained(selected,LOCATION_REL)
        _require_hydrated(marker_path)
        marker=read_json(marker_path)
        expected=location_record(old,role='library',config=self.locations.obsidian_config_relative,components=self.locations.components,identity=self.locations.library_id)
        if marker!=expected:raise OrganizationError('Selected location does not match the registered Library identity/configuration')
        mandatory=['Schema/kit-manifests/v2.json','Schema/librarian-policy.json','Schema/librarian-settings.schema.json','LLM Wiki Settings.md','scripts/librarian_tool.py','.wanderloots-llm-wiki/bootstrap/layout.py']
        if any(not contained(selected,r).is_file() for r in mandatory):raise OrganizationError('Selected Library structure is incomplete')
        for relative in mandatory+(['LLM Wiki Library.base'] if (selected/'LLM Wiki Library.base').is_file() else []):_require_hydrated(contained(selected,relative))
        if shutil.disk_usage(self.vault).free<10_000_000:raise OrganizationError('Insufficient local space for configuration staging and recovery')
        manifest=read_json(selected/'Schema/kit-manifests/v2.json')
        if manifest.get('kit_version') not in {'2.1.0', '2.1.1'}:raise OrganizationError('Reconnect requires the qualified Library 2.1 structure')
        context=Locations(self.vault,selected,destination,self.locations.obsidian_config_relative,self.locations.components,False,self.locations.library_id)
        policy=load_effective_policy(selected,locations_override=context)
        if policy['user_settings'].get('agent_access_mode')=='library_only':raise OrganizationError('Library-only policy requires its explicit host-side setup before reconnect')
        # Physical old-root protections cannot be weakened by changing location.
        for rule in policy['knowledge_systems']['protections']:
            if any(scope==old or scope.startswith(old+'/') for scope in rule['roots']):raise OrganizationError('A physical protection refers to the previous Library. Restore it and repair the explicit Settings mapping first; no protection is relaxed.')
        blocked=[]
        if not quiesced:blocked.append({'path':destination,'reason':'Close writers, pause every-device sync and confirm local hydrated files'})
        if _git_boundary(self.vault):blocked.append({'path':'.git','reason':'Git/worktree reconnection is outside the qualified structural subset'})
        payloads={};records=[];mappings={}
        def add(path,data,kind):
            denial=_policy_denial(policy,path,mutation=True)
            if denial:blocked.append({'path':path,'reason':denial});return
            target=contained(self.vault,path)
            if not target.is_file() or not target.parent.stat().st_mode&0o222:blocked.append({'path':path,'reason':'missing/read-only configuration'});return
            if target.read_bytes()==data:return
            payloads[path]=data;records.append({'path':path,'base_sha256':file_sha256(target),'result_sha256':content_sha256(data),'kind':kind})
        for role,path in [('vault',LOCATION_REL),('library',destination+'/'+LOCATION_REL)]:
            add(path,(json.dumps(location_record(destination,role=role,config=context.obsidian_config_relative,components=context.components,identity=context.library_id),indent=2)+'\n').encode(),'discovery location')
        base=selected/'LLM Wiki Library.base';hashes={}
        if base.is_file():
            rel=destination+'/LLM Wiki Library.base'
            if _policy_denial(policy,rel):blocked.append({'path':rel,'reason':'no_read'})
            else:
                payload=remap_library_base(base.read_text(),old,destination).encode()
                if payload!=base.read_bytes():
                    add(rel,payload,'supported Base folder filters')
                    baseline=next((e.get('sha256') for e in manifest.get('entries',[]) if e.get('path')=='LLM Wiki Library.base'),None)
                    if baseline==file_sha256(base):hashes['LLM Wiki Library.base']=content_sha256(payload)
        home_outside=None
        for logical in sorted(ENTRY_PAGES):
            entry=next((e for e in manifest.get('entries',[]) if e['path']==logical),None)
            path=selected/logical;rel=destination+'/'+logical
            if not entry or not path.is_file():continue
            if _policy_denial(policy,rel):blocked.append({'path':rel,'reason':'no_read'});continue
            _require_hydrated(path);original=path.read_bytes()
            payload=project_entry_links(original,logical,old,destination)
            if payload==original:continue
            if entry.get('classification')!='kit_owned' or _managed_classification(logical,original,manifest):
                blocked.append({'path':rel,'reason':'entry links require an unambiguous pristine kit baseline'});continue
            add(rel,payload,'bounded kit entry links');hashes[logical]=content_sha256(payload)
            if logical=='LLM Wiki Home.md':
                from .upgrade import _without_home_status
                body=_without_home_status(payload.decode())
                if body is not None:home_outside=content_sha256(body.encode())
        if hashes:add(destination+'/Schema/kit-manifests/v2.json',_mapped_manifest((selected/'Schema/kit-manifests/v2.json').read_bytes(),hashes,home_outside),'current installed asset baseline')
        templates=contained(self.vault,context.obsidian_config_relative+'/templates.json')
        if templates.is_file():
            rel=templates.relative_to(self.vault).as_posix()
            if _policy_denial(policy,rel,mutation=True):raise OrganizationError('Configured template settings are protected; repair them explicitly')
            _require_hydrated(templates)
            value=read_json(templates)
            if value.get('folder')==old+'/_templates':
                value['folder']=destination+'/_templates';add(templates.relative_to(self.vault).as_posix(),(json.dumps(value,indent=2)+'\n').encode(),'configured template folder')
        for rel in _metadata_library_files(selected,policy,destination):mappings[old+'/'+rel]=destination+'/'+rel
        required_bytes=sum(len(data) for data in payloads.values())*4+10_000_000
        if shutil.disk_usage(self.vault).free<required_bytes:blocked.append({'path':destination,'reason':'insufficient space for configuration staging and recovery'})
        plan={'operation':'library_reconnect','source_vault':str(self.vault),'target_vault':str(self.vault),'library_root':str(self.library),'old_library_relative':old,'library_id':self.locations.library_id,'destination':destination,'source_roots':mandatory,'remap_references':False,'quiesced':quiesced,'records':[],'configuration_records':records,'path_mappings':mappings,'structural_reference_changes':[{'kind':r['kind'],'path':r['path']} for r in records],'blocked':blocked,'excluded':[],'source_preserved':True,'semantic_changes':False,'metadata_normalization':False,'authorship_asserted':False,'model_calls':0,'memory_calls':0,'identity_verified':True,'identity_scope':'registered local identity and selected structure; no authorship or access grant','operating_conditions':'Local hydrated files, closed writers and paused sync on all devices; no distributed lock','unscanned_external_references':['Human inbound links','Dataview/custom Bases/Canvas/bookmarks','Publishing paths and external launchers/schedulers'],'safe_to_apply':bool(records) and not blocked}
        plan=self._seal_plan(plan)
        return plan,payloads

    def location_readiness(self):
        """Read-only registered paths and selected profile; no recursive discovery."""
        locations=resolve_locations(self.library,library_only=self.locations.library_only)
        if locations.library_only:
            return {'status':'unknown','checks':[{'consumer':'LLM Wiki root','path':str(self.library),'status':'blocked' if path_io_problem(self.library) else 'verified'}],
                'profile':{'status':'unknown','inspection':'Host/profile checks require an explicit host-side action'},
                'outer_library':None,'llm_wiki_root':str(self.library),'library_id':locations.library_id,
                'manual_actions':['Reopen the host-side vault for component and profile checks.'],
                'external_dependencies':{'status':'unknown','scope':'Host locations and external integrations were not inspected.'},
                'model_access':'not_tested','writes':0,'model_calls':0}
        checks=[];actions=[]
        identity='unknown'
        try:
            if locations.library_id:
                identity='verified'
                for role,root in [('vault',locations.vault_root),('library',locations.library_root)]:
                    if role=='library' and locations.library_relative=='.':continue
                    marker=contained(root,LOCATION_REL)
                    problem=path_io_problem(marker)
                    if problem or read_json(marker)!=location_record(locations.library_relative,role=role,config=locations.obsidian_config_relative,components=locations.components,identity=locations.library_id):
                        identity='blocked';break
        except (OSError,ValueError):identity='unknown'
        checks.append({'consumer':'Registered Library identity','status':identity,'library_id':locations.library_id,
                       'path':str(locations.library_root)})
        if identity!='verified':actions.append('Confirm or repair the registered Library location; directory presence alone does not verify identity.')
        for name,path in [('Outer Library',locations.vault_root),('LLM Wiki root',locations.library_root)]:
            problem=path_io_problem(path)
            checks.append({'consumer':name,'path':str(path),'status':'blocked' if problem else 'verified',**({'reason':problem} if problem else {})})
        if not locations.library_only:
            for component,relative in sorted(locations.components.items()):
                # Access exclusions apply before opening even directory metadata.
                try:
                    denial=_denial(locations.vault_root,relative)
                    if denial:
                        if component=='molecular':continue
                        checks.append({'consumer':component,'relative_path':relative,'status':'unknown','reason':'Registered location excluded by access policy; not inspected'})
                        continue
                    path=contained(locations.vault_root,relative)
                    problem=path_io_problem(path)
                    if not problem and not path.is_dir():problem='Registered component path must be a directory'
                    checks.append({'consumer':component,'relative_path':relative,'path':str(path),'status':'blocked' if problem else 'verified',**({'reason':problem} if problem else {})})
                except (ValueError,OSError) as exc:
                    checks.append({'consumer':component,'relative_path':relative,'status':'blocked','reason':io_error_reason(exc) if isinstance(exc,OSError) else str(exc)})
        context=self.profile_context() if callable(self.profile_context) else self.profile_context
        profile={'status':'unknown','inspection':'Selected profile not inspected by this command'}
        if context is not None:
            profile={'status':'unknown','inspection':'Selected managed Librarian path fields only'}
            if context.get('unverified'):
                profile['reason']='Profile path fields unavailable; verify the selected profile before reconnecting'
            elif not context.get('present'):
                profile.update(status='needs_reconnect',reason='Selected Librarian profile is not installed/connected')
            else:
                from wanderloots_expansions.profile_connection import SKILL
                root_matches=context.get('root')==str(locations.library_root)
                expected_skill=str(locations.library_root/SKILL)
                bindings=context.get('bindings') or {}
                vaults=[bindings.get(key) for key in ('LLM_WIKI_VAULT_PATH','OBSIDIAN_VAULT_PATH')] if bindings else [context.get('vault')]
                vault_matches=all(value==str(locations.vault_root) for value in vaults)
                profile.update(root={'configured':context.get('root'),'expected':str(locations.library_root),'status':'verified' if root_matches else 'needs_reconnect'},
                    vault={'status':'verified' if vault_matches else 'needs_reconnect','expected':str(locations.vault_root)},
                    skill={'expected':expected_skill,'status':'verified' if expected_skill in (context.get('skill_paths') or []) else 'needs_reconnect','scope':'Configured direct directory; enabled CLI discovery is checked separately in Components'},
                    cwd={'configured':context.get('cwd'),'status':'unknown','reason':'No supported literal local cwd was verified'})
                cwd=context.get('cwd')
                if context.get('backend') not in {None,'local'}:
                    profile['cwd']['reason']='Remote/Docker cwd and mounts require a separate manual review'
                    actions.append('Review remote/Docker mounts and cwd; this host-side check does not inspect the backend.')
                elif isinstance(cwd,str) and cwd and Path(cwd).is_absolute() and '..' not in Path(cwd).parts:
                    try:relative=Path(cwd).relative_to(locations.vault_root).as_posix()
                    except ValueError:
                        profile['cwd']['reason']='External cwd is preserved; its availability and workflow require manual review'
                    else:
                        try:
                            if relative=='.' or not _denial(locations.vault_root,relative):
                                cwd_path=contained(locations.vault_root,relative)
                                problem=path_io_problem(cwd_path)
                                if not problem and not cwd_path.is_dir():problem='Configured cwd must be an ordinary directory'
                                profile['cwd']={'configured':cwd,'status':'blocked' if problem else 'verified',**({'reason':problem} if problem else {})}
                        except (ValueError,OSError) as exc:
                            profile['cwd']={'configured':cwd,'status':'blocked','reason':io_error_reason(exc) if isinstance(exc,OSError) else str(exc)}
                statuses=[profile[key]['status'] for key in ('root','vault','skill','cwd')]
                profile['status']='needs_reconnect' if 'needs_reconnect' in statuses else 'blocked' if 'blocked' in statuses else 'unknown' if 'unknown' in statuses else 'ready'
                if profile['status']=='needs_reconnect':actions.append('Close/reopen Studio at this destination, explicitly reconnect the selected profile in Components, restart the profile and refresh checks.')
        statuses=[row['status'] for row in checks]+[profile['status']]
        status='blocked' if 'blocked' in statuses else 'needs_reconnect' if 'needs_reconnect' in statuses else 'unknown' if 'unknown' in statuses else 'ready'
        return {'status':status,'checks':checks,'profile':profile,'outer_library':str(locations.vault_root),'llm_wiki_root':str(locations.library_root),
                'library_id':locations.library_id,'manual_actions':actions,
                'external_dependencies':{'status':'unknown','scope':'External automation, shortcuts, custom configuration and mounts are not searched or rewritten; review their paths manually.'},
                'runtime_restart':'A completed structural move requires closing/reopening Studio and Obsidian; this read-only check cannot verify other running processes.',
                'model_access':'not_tested','writes':0,'model_calls':0}

    def connection_check(self,*,selected_paths=None,plan_id=None):
        """Inspect one recorded mapping and explicitly selected references only."""
        require_runtime(self.library)
        if pending_organization(self.library):raise OrganizationError('Recover pending organization first')
        readiness=self.location_readiness()
        if not selected_paths and not plan_id:
            pointer=read_json(contained(self.vault,CONTROL+'/current.json'))
            recorded=pointer.get('plan_id')
            if not isinstance(recorded,str) or not re.fullmatch('[a-f0-9]{64}',recorded):recorded=None
            return {'plan_id':recorded,'readiness':readiness,'supported':[],'blocked':[],'unsupported':[],
                    'mapping_status':'recorded_not_checked' if recorded else 'not_selected',
                    'mapping_scope':'Recorded ID only; select reference paths for mapping verification','writes':0,'model_calls':0},{}
        if plan_id:
            state=self._state(plan_id)
        else:
            pointer=read_json(contained(self.vault,CONTROL+'/current.json'))
            if not pointer.get('plan_id'):
                if selected_paths:raise OrganizationError('Choose an exact completed structural mapping before checking selected references')
                return {'readiness':readiness,'supported':[],'blocked':[],'unsupported':[],'mapping_status':'not_selected','writes':0,'model_calls':0},{}
            state=self._state(pointer['plan_id'])
        plan=state['plan']
        if plan['operation']=='vault_rename' and not selected_paths and state['phase']=='finalized' and plan.get('library_id')==self.locations.library_id:
            return {'plan_id':plan['plan_id'],'readiness':readiness,'supported':[],'blocked':[],'unsupported':[],'mapping_status':'directory_only','writes':0,'model_calls':0},{}
        if plan['operation'] not in LIBRARY_OPERATIONS or state['phase']!='finalized' or plan['destination']!=self.locations.library_relative or plan.get('library_id')!=self.locations.library_id:raise OrganizationError('Mapping is stale or belongs to another Library location')
        output={'readiness':readiness,'plan_id':plan['plan_id'],'library_id':self.locations.library_id,'old_library':plan['old_library_relative'],'new_library':plan['destination'],'supported':[],'blocked':[],'unsupported':[],'outside_selected_scope':'Human folders, custom queries, bookmarks, publication and external launch/scheduler references are not scanned','model_calls':0,'memory_calls':0,'writes':0}
        payloads={}
        for rel in sorted(set(selected_paths or [])):
            safe_relative(rel,portable=False)
            denial=_denial(self.vault,rel)
            if denial:output['blocked'].append({'path':rel,'reason':denial});continue
            path=contained(self.vault,rel)
            if not path.is_file() or path.suffix!='.md':output['unsupported'].append({'path':rel,'reason':'Select a Markdown reference note; custom Base/Canvas/Dataview repair is not qualified'});continue
            if rel.startswith(self.locations.library_relative+'/') or rel.split('/')[0] in {'Raw','Review','Wiki'}:output['unsupported'].append({'path':rel,'reason':'Compiled knowledge/provenance requires the ordinary Librarian Review workflow'});continue
            original=path.read_bytes();rendered,changes,issues=_references(original.decode(),rel,rel,plan['path_mappings'],remap=True,exact_only=True,old_prefix=plan['old_library_relative'])
            exact=changes
            output['unsupported']+=issues
            writable=_denial(self.vault,rel,mutation=True) is None
            output['supported']+= [{**change,'writable':writable} for change in exact]
            if changes and not writable:output['blocked'].append({'path':rel,'reason':'no_write; repair this reference manually'})
            if changes and writable and not issues:payloads[rel]=rendered.encode()
        return output,payloads

    def preview_connection_repair(self,*,selected_paths,plan_id,quiesced=False):
        check,payloads=self.connection_check(selected_paths=selected_paths,plan_id=plan_id)
        records=[{'path':rel,'base_sha256':file_sha256(contained(self.vault,rel)),'result_sha256':content_sha256(data)} for rel,data in payloads.items()]
        plan={'operation':'connection_repair','target_vault':str(self.vault),'source_vault':str(self.vault),'library_root':str(self.library),'destination':self.locations.library_relative,'old_library_relative':self.locations.library_relative,'library_id':self.locations.library_id,'mapping_plan_id':plan_id,'source_roots':selected_paths,'quiesced':quiesced,'records':[],'configuration_records':records,'path_mappings':{},'structural_reference_changes':check['supported'],'blocked':check['blocked']+check['unsupported'],'excluded':[],'source_preserved':False,'human_prose_changed':False,'structural_reference_tokens_only':True,'semantic_changes':False,'remap_references':True,'model_calls':0,'memory_calls':0,'safe_to_apply':bool(records) and not check['blocked'] and not check['unsupported'] and quiesced}
        plan=self._seal_plan(plan)
        return plan,payloads

    def preview_component(self,component,choice,*,destination=None,home=None,quiesced=False,identity_hint=None):
        return self._component_plan(component,choice,destination=destination,home=home,quiesced=quiesced,identity_hint=identity_hint)[0]

    def _component_plan(self,component,choice,*,destination=None,home=None,quiesced=False,identity_hint=None):
        from .settings import prepare_settings_update,settings_report
        require_runtime(self.library)
        if pending_organization(self.library):raise OrganizationError('Recover pending organization first')
        if component not in {'garden','molecular'} or choice not in {'create','connect','skip'}:raise OrganizationError('Choose Create, Connect existing or Skip')
        if component=='molecular' and choice=='create':raise OrganizationError('The future MZ starter is not installed by this Library; connect an existing folder or skip')
        policy=load_effective_policy(self.library)
        if component=='garden' and choice=='create':
            from .settings import garden_starter_available
            if not garden_starter_available(self.library,policy):raise OrganizationError('This Library does not include a Garden starter. Connect an existing Garden or Skip; existing notes stay unchanged.')
        if self.locations.library_only or policy['user_settings']['agent_access_mode']=='library_only':raise OrganizationError('Component setup requires an explicit host-side action')
        values=settings_report(self.library)['values'];blocked=[];payloads={};records=[]
        components=dict(self.locations.components);identity=self.locations.library_id or identity_hint or content_sha256(uuid4().hex)
        updates={component+'_setup_choice':choice};asset_hashes={};version=None;template_folder=None
        if choice!='skip':
            destination=destination or components.get(component) or ('Human/Garden' if component=='garden' else 'Human/MZ')
            safe_relative(destination)
            if self.locations.library_relative!='.' and (_within(destination,self.locations.library_relative) or _within(self.locations.library_relative,destination)):raise OrganizationError('Choose a human folder outside Library')
            if self.locations.library_relative=='.' and destination.split('/')[0] in LIBRARY_FOLDERS:raise OrganizationError('Choose a human folder outside managed Library folders')
            denial=_policy_denial(policy,destination)
            if denial:raise OrganizationError('Selected folder is excluded from reading; no content was opened')
            selected=contained(self.vault,destination)
            if choice=='connect' and not selected.is_dir():raise OrganizationError('Select an existing contained folder; no basename search is performed')
            if choice=='create' and selected.exists():raise OrganizationError('This destination already exists. Connect it, or choose a new folder; nothing is overwritten')
            for key,root in components.items():
                if key!=component and (_within(destination,root) or _within(root,destination)):raise OrganizationError('Selected folder overlaps another registered component')
            components[component]=destination
            protected=[destination]
            if component=='garden':
                home=home or (values.get('garden_home') if _within(values.get('garden_home') or '',destination) else None) or destination+('/Garden Home.md' if choice=='create' else '/Home.md');safe_relative(home)
                if not _within(home,destination):raise OrganizationError('Choose a Home inside the selected Garden')
                if choice=='connect' and not contained(self.vault,home).is_file():raise OrganizationError('Choose the existing Garden Home note explicitly')
                if _policy_denial(policy,home):raise OrganizationError('Selected Home is excluded from reading')
                prior=values.get('garden_roots',[])
                updates.update(garden_roots=sorted(set([destination]+prior)),garden_home=home)
                if choice=='create':updates['garden_creation_root']=destination
            else:updates['molecular_zettelkasten_root']=destination
            if choice=='create':
                if not quiesced:blocked.append({'path':destination,'reason':'Close writers, pause sync on all devices and confirm hydrated local files'})
                config_path=self.locations.obsidian_config_relative+'/templates.json'
                if _policy_denial(policy,config_path):raise OrganizationError('Configured template settings are excluded from reading')
                template_config=contained(self.vault,config_path)
                if template_config.is_file():_require_hydrated(template_config)
                configured=read_json(template_config).get('folder') or 'Templates'
                safe_relative(configured);template_folder=configured+'/Garden'
                protected+=[template_folder,destination+'/Examples']
                payloads,version=_render_component_garden(self.library,policy,self.locations.library_relative,destination,home,template_folder)
                updates['librarian_no_read_paths']=sorted(set(values.get('librarian_no_read_paths',[])+[destination+'/Guide Garden']))
                asset_hashes={p:content_sha256(data) for p,data in payloads.items()}
                for rel,data in sorted(payloads.items()):
                    conflict=_collision(self.vault,rel);denial=_denial(self.vault,rel,mutation=True)
                    if conflict or denial:blocked.append({'path':rel,'reason':conflict or denial});continue
                    parent=contained(self.vault,rel).parent
                    while not parent.exists():parent=parent.parent
                    if not parent.stat().st_mode&0o222:blocked.append({'path':rel,'reason':'read-only destination'})
                    records.append({'path':rel,'base_sha256':None,'result_sha256':content_sha256(data),'kind':'verified Garden starter asset'})
            updates['librarian_human_authoring_paths']=sorted(set(values.get('librarian_human_authoring_paths',[])+protected))
            updates['librarian_no_write_paths']=sorted(set(values.get('librarian_no_write_paths',[])+protected))
        settings_rel=self.locations.library_relative+'/'+ 'LLM Wiki Settings.md' if self.locations.library_relative!='.' else 'LLM Wiki Settings.md'
        prepared=prepare_settings_update(self.library,updates,file_sha256(self.library/'LLM Wiki Settings.md'))
        def configure(rel,data,kind):
            if _policy_denial(policy,rel,mutation=True):blocked.append({'path':rel,'reason':'protected configuration'});return
            path=contained(self.vault,rel)
            if path.is_file():
                _require_hydrated(path)
                if not path.stat().st_mode&0o222:blocked.append({'path':rel,'reason':'read-only configuration'});return
            parent=path.parent
            while not parent.exists():parent=parent.parent
            if not parent.stat().st_mode&0o222:blocked.append({'path':rel,'reason':'read-only configuration directory'});return
            base=file_sha256(path)
            if base==content_sha256(data):return
            payloads[rel]=data;records.append({'path':rel,'base_sha256':base,'result_sha256':content_sha256(data),'kind':kind})
        configure(settings_rel,prepared['content'].encode(),'remembered choice and additive human protections')
        # Skip changes only the preference. Existing locations, assets, enabled state and protections remain.
        if choice!='skip':
            for role,prefix in [('vault',''),('library','' if self.locations.library_relative=='.' else self.locations.library_relative+'/')]:
                if role=='library' and self.locations.library_relative=='.':continue
                configure(prefix+LOCATION_REL,(json.dumps(location_record(self.locations.library_relative,role=role,config=self.locations.obsidian_config_relative,components=components,identity=identity),indent=2)+'\n').encode(),'explicit component location')
            rel=('.wanderloots-llm-wiki/durable/component-setup/'+component+'.json')
            rel=rel if self.locations.library_relative=='.' else self.locations.library_relative+'/'+rel
            if _policy_denial(policy,rel):raise OrganizationError('Installed component metadata is excluded from reading')
            prior_record=read_json(contained(self.vault,rel))
            record={'component':component,'location':destination,'ownership':'installed_starter_assets' if choice=='create' else 'connected_existing','installed_version':version,'installed_assets':asset_hashes,'template_folder':template_folder,'connected_note_bodies_read':0,'authorship_asserted':False}
            if choice=='connect' and prior_record.get('location')==destination and prior_record.get('installed_assets'):record={**prior_record,'ownership':'installed_starter_assets'}
            configure(rel,(json.dumps(record,indent=2)+'\n').encode(),'installed ownership/version separate from preference')
        required=sum(len(data) for data in payloads.values())*4+10_000_000
        if shutil.disk_usage(self.vault).free<required:blocked.append({'path':destination or settings_rel,'reason':'insufficient local staging/recovery space'})
        plan={'operation':'component_setup','component':component,'choice':choice,'destination':destination,'home':home,'template_folder':template_folder,'library_id':identity if choice!='skip' else self.locations.library_id,'target_vault':str(self.vault),'source_vault':str(self.vault),'library_root':str(self.library),'source_roots':[],'records':[],'configuration_records':records,'path_mappings':{},'blocked':blocked,'excluded':[],'source_preserved':True,'semantic_changes':False,'authorship_asserted':False,'model_calls':0,'memory_calls':0,'connected_note_bodies_read':0,'quiesced':quiesced,'settings_updates':updates,'runtime_enabled_unchanged':True,'obsidian_configuration_unchanged':True,'starter_asset_count':len(asset_hashes),'required_free_bytes':required,'safe_to_apply':bool(records) and not blocked}
        plan=self._seal_plan(plan)
        return plan,payloads

    def _write_preflight(self, plan):
        """Budget targets and generated recovery/audit paths without creating them."""
        changes=[]
        for record in plan.get('records',[]):
            changes.append({'path':record['target'],'operation':'create','base_sha256':None,'result_bytes':record.get('result_bytes',record.get('bytes',0))+512})
            if record.get('delete_source'):
                changes.append({'path':record['source'],'operation':'delete','base_sha256':record['source_sha256']})
        for record in plan.get('configuration_records',[]):
            changes.append({'path':record['path'],'operation':'replace' if record.get('base_sha256') else 'create','base_sha256':record.get('base_sha256'),'result_bytes':len(record.get('content','').encode()) or 8192})
        from .locations import vault_launcher
        for row in plan.get('vault_launchers',[]):
            changes.append({'path':row['path'],'operation':'replace','base_sha256':row['base_sha256'],'result_bytes':len(vault_launcher(Path(row['path']).name))})
        for row in plan.get('directory_records',[]):
            changes.append({'operation':'remove_empty_directory',**row})
        host=plan.get('host_configuration_change')
        if host:changes.append({'path':host['path'],'operation':'replace','base_sha256':host['base_sha256'],'result_bytes':8192})
        if plan['operation'] in LIBRARY_OPERATIONS:
            for rel in (LOCATION_REL,plan['destination']+'/'+LOCATION_REL):
                changes.append({'path':rel,'operation':'replace','base_sha256':file_sha256(contained(self.vault,rel)),'result_bytes':8192})
        record_root=contained(self.vault,plan['destination']) if plan['operation'] in LIBRARY_OPERATIONS-{'library_attach'} else self.library
        budget=self._audit_write_preflight(changes,record_root)
        if plan['operation']=='vault_rename':
            new_vault=Path(plan['renamed_vault'])
            new_library=Path(plan['renamed_library_root'])
            projected=self._audit_write_preflight(changes,new_library,vault=new_vault,inspect_io=False)
            budget={**budget,'safe_to_write':budget['safe_to_write'] and projected['safe_to_write'],
                    'blocked':[*budget['blocked'],*projected['blocked']],
                    'checked_write_paths':budget['checked_write_paths']+projected['checked_write_paths']}
        return budget

    def _audit_write_preflight(self,changes,record_root,*,run_id=None,vault=None,inspect_io=True):
        from .paths import run_root
        vault=vault or self.vault
        run_id=run_id or 'run_'+'0'*32
        extra=[vault/CONTROL/('0'*64+'.json'),vault/CONTROL/'current.json',
               record_root/ACTIVE,run_root(record_root,run_id)/'run.json',
               run_root(record_root,run_id)/'events.jsonl',
               receipt_path(record_root,'receipt_'+'0'*32),receipt_index_path(record_root)]
        return transaction_write_preflight(vault,changes,run_id=run_id,extra_paths=extra,inspect_io=inspect_io)

    def _seal_plan(self,plan):
        """A restored attempt needs a new reviewed identity, never a journal reset."""
        plan=dict(plan)
        if plan['operation'] in {'vault_rename','library_consolidation','library_relocation','library_reconnect'}:
            new_vault=plan.get('renamed_vault',str(self.vault))
            new_root=plan.get('renamed_library_root',str(contained(self.vault,plan['destination'])))
            plan['location_effects']={'before':{'vault':str(self.vault),'root':str(self.library),'library_id':self.locations.library_id},
                'after':{'vault':new_vault,'root':new_root,'library_id':plan.get('library_id')},
                'registered_components':[{'component':key,'relative_path':value,'before':str(self.vault/value),'after':str(Path(new_vault)/value),'content_changed':False} for key,value in sorted(self.locations.components.items())],
                'restart_required':True,'profile_reconnect':'explicit separate preview after reopening',
                'external_dependencies':'External automation, shortcuts, mounts and custom configuration are unverified; review their paths manually. No broad scan or rewrite is performed.'}
        budget=self._write_preflight(plan)
        plan['write_preflight']=budget
        if budget['blocked']:
            plan['blocked']=[*plan['blocked'],*budget['blocked']]
            plan['safe_to_apply']=False
        base={k:v for k,v in plan.items() if k not in {'plan_id','retry_after'}}
        candidate=dict(base)
        for _ in range(1000):
            candidate['plan_id']=content_sha256({k:v for k,v in candidate.items() if k!='plan_id'})
            if not read_json(self._control(candidate['plan_id'])):return candidate
            state=self._state(candidate['plan_id'])
            if state['plan']!=candidate:raise OrganizationError('Saved organization preview does not match current inputs')
            if state.get('phase')=='finalized':return candidate
            if state.get('phase') not in {'recovered','rolled_back'}:
                raise OrganizationError('Recover the original organization attempt before a new preview')
            candidate={**base,'retry_after':self._restored_attempt_proof(state)}
        raise OrganizationError('Organization retry history exceeds the bounded preview; retain it for manual review')

    def _restored_attempt_proof(self,state):
        """Bind the existing terminal journal/receipt/checkpoint without changing it."""
        rollback=state['phase']=='rolled_back'
        run_id=state.get('rollback_run_id' if rollback else 'run_id')
        receipt_id=state.get('rollback_receipt_id' if rollback else 'receipt_id')
        if (not isinstance(run_id,str) or not re.fullmatch(r'run_[a-f0-9]{32}',run_id)
                or not isinstance(receipt_id,str) or not re.fullmatch(r'receipt_[a-f0-9]{32}',receipt_id)):
            raise OrganizationError('The restored organization attempt has incomplete receipt identity')
        record_root=contained(self.vault,state['record_root'])
        receipt_file=contained(self.vault,receipt_path(record_root,receipt_id).relative_to(self.vault).as_posix())
        checkpoint_file=contained(self.vault,checkpoint_path(self.vault,run_id).relative_to(self.vault).as_posix())
        receipt=read_json(receipt_file);checkpoint=read_json(checkpoint_file)
        tx=receipt.get('transaction') if isinstance(receipt,dict) else None
        unstarted=(state['plan']['operation']=='vault_rename' and not checkpoint_file.exists()
                   and not rollback and isinstance(tx,dict)
                   and set(tx)=={'transaction_id','phase','allowlisted_paths','base_hashes','completed_side_effects'}
                   and re.fullmatch(r'txn_[a-f0-9]{32}',tx.get('transaction_id',''))
                   and tx.get('phase')=='finalized' and tx.get('allowlisted_paths')==[]
                   and tx.get('base_hashes')=={} and tx.get('completed_side_effects')==[]
                   and isinstance(receipt.get('operation'),dict) and receipt['operation'].get('unstarted_transaction') is True)
        phase='finalized' if rollback else 'recovered'
        reason='ORGANIZATION_ROLLED_BACK' if rollback else 'ORGANIZATION_RECOVERED'
        operation='organization_rollback' if rollback else 'organization_recovery'
        details=receipt.get('operation') if isinstance(receipt,dict) else None
        reasons=receipt.get('reason_codes') if isinstance(receipt,dict) else None
        if (not isinstance(receipt,dict) or not isinstance(checkpoint,dict)
                or not isinstance(details,dict) or not isinstance(reasons,list)
                or receipt.get('content_sha256')!=content_sha256({k:v for k,v in receipt.items() if k!='content_sha256'})
                or receipt.get('receipt_id')!=receipt_id or receipt.get('run_id')!=run_id
                or receipt.get('verdict')!=('pass' if rollback else 'failed')
                or reason not in reasons
                or details.get('type')!=operation
                or details.get('plan_id')!=state['plan']['plan_id']
                or (not rollback and details.get('rolled_back_attempt') is not False)
                or (not unstarted and (checkpoint.get('run_id')!=run_id or checkpoint.get('phase')!=phase
                or not isinstance(checkpoint.get('transaction_id'),str) or not checkpoint['transaction_id']
                or receipt.get('transaction')!=checkpoint))):
            raise OrganizationError('The restored organization receipt/checkpoint cannot be verified; retain the original attempt')
        return {'plan_id':state['plan']['plan_id'],'run_id':run_id,'receipt_id':receipt_id,
                'journal_sha256':file_sha256(self._control(state['plan']['plan_id'])),
                'receipt_sha256':file_sha256(receipt_file),'checkpoint_sha256':file_sha256(checkpoint_file)}

    def _control(self,plan_id):
        if not re.fullmatch('[a-f0-9]{64}',plan_id or ''):raise OrganizationError('Exact plan identifier required')
        return contained(self.vault,CONTROL+'/'+plan_id+'.json')

    def apply(self,plan,*,fail_after_phase=None):
        if plan.get('operation')=='vault_rename':return self._apply_vault_rename(plan,fail_after_phase=fail_after_phase)
        if plan.get('operation')=='library_attach':
            if read_json(self._control(plan.get('plan_id'))):
                saved=self._state(plan['plan_id'])
                if saved['plan']!=plan:raise OrganizationError('Saved fresh attachment plan does not match this request')
                if saved.get('phase')=='finalized':return saved
                raise OrganizationError('This attachment already ran; recover it before a new preview')
            # Bind the entire fresh preview before even creating a host lock.
            from .fresh_attachment import preview_attachment
            fresh,_=preview_attachment(self,Path(plan['source_vault']),plan['fresh_component_sha256'],quiesced=plan['quiesced'],identity=plan['library_id'])
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Fresh attachment changed or is blocked; preview again')
        with file_lock(self.vault,'organization'):
            return self._apply(plan,fail_after_phase=fail_after_phase)

    def _apply(self,plan,*,fail_after_phase=None):
        if plan.get('target_vault')!=str(self.vault):raise OrganizationError('Plan belongs to another target')
        prior=read_json(self._control(plan.get('plan_id')))
        if prior and prior.get("plan") != plan:raise OrganizationError("Saved plan does not match this request")
        if prior.get('phase')=='finalized':return prior
        if prior:raise OrganizationError('This plan already ran; recover or preview a new plan')
        if plan['operation']=='library_attach':
            from .fresh_attachment import preview_attachment
            fresh,payloads=preview_attachment(self,Path(plan['source_vault']),plan['fresh_component_sha256'],quiesced=plan['quiesced'],identity=plan['library_id'])
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Fresh attachment changed or is blocked; preview again')
            changes=[{'operation':'create','path':r['path'],'base_sha256':None,'content_base64':base64.b64encode(payloads[r['path']]).decode()} for r in plan['configuration_records']]
            return self._transact(plan,changes,self.library,fail_after_phase=fail_after_phase)
        if plan['operation']=='component_setup':
            fresh,payloads=self._component_plan(plan['component'],plan['choice'],destination=plan['destination'],home=plan['home'],quiesced=plan['quiesced'],identity_hint=plan.get('library_id'))
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Component setup changed or is blocked; preview again')
            changes=[{'operation':'create' if r['base_sha256'] is None else 'replace','path':r['path'],'base_sha256':r['base_sha256'],'content_base64':base64.b64encode(payloads[r['path']]).decode()} for r in plan['configuration_records']]
            return self._transact(plan,changes,self.library,fail_after_phase=fail_after_phase)
        if plan['operation']=='migration_cleanup':
            fresh=self.preview_cleanup(plan['mapping_plan_id'],quiesced=plan['quiesced'])
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Cleanup changed or is blocked; no directories removed. Preview again.')
            changes=[{'operation':'remove_empty_directory',**row} for row in plan['directory_records']]
            return self._transact(plan,changes,self.library,fail_after_phase=fail_after_phase)
        if plan['operation']=='connection_repair':
            fresh,payloads=self.preview_connection_repair(selected_paths=plan['source_roots'],plan_id=plan['mapping_plan_id'],quiesced=plan['quiesced'])
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Reference repair plan changed or is blocked')
            changes=[{'operation':'replace','path':r['path'],'base_sha256':r['base_sha256'],'content_base64':base64.b64encode(payloads[r['path']]).decode()} for r in plan['configuration_records']]
            return self._transact(plan,changes,self.library,fail_after_phase=fail_after_phase)
        if plan['operation']=='library_reconnect':
            fresh,payloads=self._reconnect_plan(plan['destination'],quiesced=plan['quiesced'])
            if fresh!=plan or not fresh['safe_to_apply']:raise OrganizationError('Reconnect plan changed or is blocked; preview again')
            changes=[{'operation':'replace','path':r['path'],'base_sha256':r['base_sha256'],'content_base64':base64.b64encode(payloads[r['path']]).decode()} for r in plan['configuration_records']]
            return self._transact(plan,changes,contained(self.vault,plan['destination']),fail_after_phase=fail_after_phase)
        fresh=self.preview(plan['operation'],destination=plan['destination'],source_vault=plan['source_vault'],source_roots=plan['source_roots'],remap=plan['remap_references'],quiesced=plan['quiesced'],identity_hint=plan.get('library_id'))
        if not fresh['safe_to_apply']:raise OrganizationError('Move is blocked: '+ '; '.join(row['reason'] for row in fresh['blocked'][:3]))
        if fresh!=plan:raise OrganizationError('Plan changed or contains blocked references/conflicts; preview again')
        record_root=contained(self.vault,plan['destination']) if plan['operation'] in LIBRARY_OPERATIONS else self.library
        source=Path(plan['source_vault']);changes=[]
        for record in plan['records']:
            source_path = contained(source, record["source"])
            original=source_path.read_bytes()
            if content_sha256(original)!=record['source_sha256']:raise OrganizationError('Source changed before staging')
            if "source_mode" in record and file_mode(source_path) != record["source_mode"]:
                raise OrganizationError("Source permissions changed before staging")
            result=original
            logical=PurePosixPath(record['source']).relative_to(plan['old_library_relative']).as_posix() if plan['operation']=='library_relocation' else record['source']
            if logical==LOCATION_REL and plan['operation'] in LIBRARY_OPERATIONS:
                result=(json.dumps(location_record(plan['destination'],role='library',config=self.locations.obsidian_config_relative,components=self.locations.components,identity=plan['library_id']),indent=2)+'\n').encode()
            elif plan['operation'] in LIBRARY_OPERATIONS and logical in ENTRY_PAGES:
                result=project_entry_links(original,logical,plan['old_library_relative'],plan['destination'])
            elif record['source'].endswith('.md') and plan['operation'] not in LIBRARY_OPERATIONS:result=_references(original.decode(),record['source'],record['target'],plan['path_mappings'],remap=plan['remap_references'])[0].encode()
            elif record['source'].endswith('.base') and plan['operation'] in LIBRARY_OPERATIONS:
                result=remap_library_base(original.decode(),plan['old_library_relative'],plan['destination']).encode()
            elif logical=='Schema/kit-manifests/v2.json' and plan['operation'] in LIBRARY_OPERATIONS:
                result=_mapped_manifest(original,plan['installed_asset_hashes'],plan.get('installed_home_outside_status_sha256'),user_owned_ignore=bool(plan.get('retained_host_files')))
            if content_sha256(result)!=record['result_sha256']:raise OrganizationError('Rendered structural bytes do not match preview')
            modes = {"base_mode": None, "result_mode": record.get("destination_mode", record["source_mode"])} if "source_mode" in record else {}
            changes.append({'operation':'create','path':record['target'],'base_sha256':None,'content_base64':base64.b64encode(result).decode(), **modes})
        if plan['operation'] in LIBRARY_OPERATIONS:
            for role,rel in [('vault',LOCATION_REL),('library',plan['destination']+'/'+LOCATION_REL)]:
                if any(change['path']==rel for change in changes):continue
                payload=json.dumps(location_record(plan['destination'],role=role,config=self.locations.obsidian_config_relative,components=self.locations.components,identity=plan['library_id']),indent=2)+'\n'
                changes.append({'operation':'create' if file_sha256(contained(self.vault,rel)) is None else 'replace','path':rel,'base_sha256':file_sha256(contained(self.vault,rel)),'content':payload})
            host=plan.get('host_configuration_change')
            if host:
                path=contained(self.vault,host['path']);value=read_json(path);value['folder']=host['to'];changes.append({'operation':'replace','path':host['path'],'base_sha256':host['base_sha256'],'content':json.dumps(value,indent=2)+'\n'})
        launchers={item['path']:item for item in plan.get('vault_launchers',[])}
        from .locations import vault_launcher
        for record in plan['records']:
            modes = {}
            if "source_mode" in record:
                modes = {"base_mode": record["source_mode"], "result_mode": record["source_mode"] if record["source"] in launchers else None}
            if record['source'] in launchers:
                changes.append({'operation':'replace','path':record['source'],'base_sha256':record['source_sha256'],'content':vault_launcher(Path(record['source']).name), **modes})
            elif record['delete_source']:
                changes.append({'operation':'delete','path':record['source'],'base_sha256':record['source_sha256'], **modes})
        return self._transact(plan,changes,record_root,fail_after_phase=fail_after_phase)

    def _transact(self,plan,changes,record_root,*,fail_after_phase=None):
        # Recheck the exact rendered transaction before creating its run/control
        # state. Preview covers the same generated path classes conservatively.
        budget=self._audit_write_preflight(changes,record_root)
        if not budget['safe_to_write']:
            first=budget['blocked'][0]
            raise OrganizationError(first['reason']+': '+first['path'])
        from .organization_git import assert_protected_git
        try:assert_protected_git(self.vault,plan.get('git_boundary'))
        except ValueError as exc:raise OrganizationError(str(exc)) from exc
        policy_override=None
        if plan['operation']=='library_attach':
            from .fresh_attachment import attachment_policy
            policy_override=attachment_policy(plan)
        if plan['operation']=='library_reconnect':
            from .locations import Locations
            context=Locations(self.vault,record_root,plan['destination'],self.locations.obsidian_config_relative,self.locations.components,False,self.locations.library_id)
            policy_override=load_effective_policy(record_root,locations_override=context)
        recorder=RunRecorder.start(record_root,plan['operation'],scope={'eligible_inputs':plan['source_roots'],'explicit_exclusions':sorted(EXCLUDED),'targets':[r.get('target',r.get('path')) for r in [*plan['records'],*plan.get('configuration_records',[]),*plan.get('directory_records',[])]]},host_context={'model_egress':{'sent':False}},policy_override=policy_override)
        # Derived audit growth belongs to this checkpoint, not a later edit.
        finished_at=utc_now();derived_results={}
        index_rel=receipt_index_path(record_root).relative_to(self.vault).as_posix()
        for change in changes:
            if change['path']!=index_rel or change['operation']=='delete':continue
            original=base64.b64decode(change['content_base64']) if 'content_base64' in change else change['content'].encode()
            row={'receipt_id':recorder.run['receipt_id'],'run_id':recorder.run_id,'finished_at':finished_at,'verdict':'pass','reason_codes':['ORGANIZATION_APPLIED']}
            payload=original+(b'' if not original or original.endswith(b'\n') else b'\n')+(json.dumps(row,ensure_ascii=False,sort_keys=True)+'\n').encode()
            change.pop('content',None);change['content_base64']=base64.b64encode(payload).decode();derived_results[index_rel]=content_sha256(payload)
        state={'plan':plan,'run_id':recorder.run_id,'receipt_id':recorder.run['receipt_id'],'record_root':record_root.relative_to(self.vault).as_posix() or '.','phase':'prepared','previous_mapping_plan_id':read_json(contained(self.vault,CONTROL+'/current.json')).get('plan_id')}
        atomic_write_json(self._control(plan['plan_id']),state)
        atomic_write_json(record_root/ACTIVE,{'plan_id':plan['plan_id'],'phase':'prepared'})
        checkpoint=apply_transaction(self.vault,recorder.run_id,changes,blocking=False,allowed_paths=[c['path'] for c in changes],fail_after_phase=fail_after_phase,defer_finalize=True)
        for record in [*plan['records'],*plan.get('configuration_records',[])]:
            if file_sha256(contained(self.vault,record.get('target',record.get('path'))))!=derived_results.get(record.get('target',record.get('path')),record['result_sha256']):raise OrganizationError('Destination verification failed')
        for row in plan.get('directory_records',[]):
            if directory_metadata(contained(self.vault,row['path'])) is not None:raise OrganizationError('Cleanup destination was recreated; preserve the journal')
        receipt=recorder.finalize('pass',['ORGANIZATION_APPLIED'],finished_at=finished_at,affected_paths=[c['path'] for c in changes],transaction={**checkpoint,'phase':'finalized'},operation={'type':plan['operation'],'plan_id':plan['plan_id'],'path_mappings':plan['path_mappings'],'source_preserved':plan['source_preserved'],'semantic_changes':False})
        _index_receipt_once(record_root,receipt)
        finalize_transaction(self.vault,recorder.run_id)
        state.update(phase='finalized',receipt_ref=str(receipt_path(record_root,receipt['receipt_id'])),connect_ready=plan['destination'])
        if plan['operation']=='migration_cleanup':state.update(cleanup_completed=True,connect_ready=None)
        atomic_write_json(self._control(plan['plan_id']),state)
        if plan['operation'] in LIBRARY_OPERATIONS:atomic_write_json(contained(self.vault,CONTROL+'/current.json'),{'plan_id':plan['plan_id']})
        (record_root/ACTIVE).unlink(missing_ok=True)
        return state

    def _state(self,plan_id):
        state=read_json(self._control(plan_id))
        plan=state.get('plan',{})
        if plan.get('plan_id')!=plan_id or content_sha256({k:v for k,v in plan.items() if k!='plan_id'})!=plan_id:
            raise OrganizationError('Saved structural plan changed or belongs to another vault')
        if plan.get('target_vault')!=str(self.vault) and (not self.locations.library_id or plan.get('library_id')!=self.locations.library_id):raise OrganizationError('Vault location changed without a registered matching identity')
        from .organization_git import assert_protected_git
        try:assert_protected_git(self.vault,self._rename_boundary(plan))
        except ValueError as exc:raise RecoveryConflict(str(exc)) from exc
        original_library=Path(plan['library_root'])
        original_vault=Path(plan['target_vault'])
        expected=plan['destination'] if plan['operation'] in LIBRARY_OPERATIONS else original_library.relative_to(original_vault).as_posix()
        if state.get('record_root')!=expected:raise OrganizationError('Receipt location changed; manual repair required')
        for key in ('run_id','receipt_id','rollback_run_id','rollback_receipt_id'):
            if key in state and not re.fullmatch(('receipt' if 'receipt' in key else 'run')+r'_[a-f0-9]{32}',state[key]):
                raise OrganizationError('Invalid structural journal identifier')
        return state

    def recover(self,plan_id):
        with file_lock(self.vault,'organization'):
            state=self._state(plan_id)
            if not state:raise OrganizationError('Organization plan not found')
            if state['plan']['operation']=='vault_rename':return self._recover_vault_rename(state)
            if state.get('phase') in {'finalized','recovered','rolled_back'}:
                if state['plan']['operation']=='library_attach':
                    active=contained(self.vault,state['record_root'])/ACTIVE
                    marker=read_json(active)
                    # An exact owned active marker identifies unfinished cleanup.
                    # Without it this terminal call only acknowledges prior work.
                    if marker in ({'plan_id':plan_id,'phase':'prepared'}, {'plan_id':plan_id,'phase':'rollback_prepared'}):
                        current=contained(self.vault,CONTROL+'/current.json')
                        own=content_sha256((json.dumps({'plan_id':plan_id},indent=2,sort_keys=True)+'\n').encode())
                        prior=state['plan'].get('connection_record_base_sha256')
                        desired=own if state['phase']=='finalized' else content_sha256((json.dumps({'plan_id':state.get('previous_mapping_plan_id')},indent=2,sort_keys=True)+'\n').encode())
                        allowed={desired, prior if marker['phase']=='prepared' else own}
                        if file_sha256(current) not in allowed:raise RecoveryConflict('Attachment connection record changed; no files changed')
                        checkpoint=read_json(checkpoint_path(self.vault,state.get('rollback_run_id') if state['phase']=='rolled_back' else state['run_id']))
                        if state['phase']!='recovered':
                            if checkpoint.get('phase')!='finalized':raise RecoveryConflict('Attachment finalization checkpoint is incomplete')
                            for record in checkpoint['changes']:
                                if file_sha256(contained(self.vault,record['path']))!=record['result_sha256']:raise RecoveryConflict('Later edit blocks connection finalization; no files changed')
                        self._finish_connection_state(state)
                else:
                    # A terminal historical acknowledgement must not overwrite
                    # a later completed mapping or another attempt's marker.
                    marker=read_json(contained(self.vault,state['record_root'])/ACTIVE)
                    if marker in ({'plan_id':plan_id,'phase':'prepared'}, {'plan_id':plan_id,'phase':'rollback_prepared'}):
                        self._finish_connection_state(state)
                return state
            if state['plan']['operation']=='library_attach':
                current=contained(self.vault,CONTROL+'/current.json')
                expected=state['plan'].get('connection_record_base_sha256')
                if state.get('phase')=='rollback_prepared':
                    expected=content_sha256((json.dumps({'plan_id':plan_id},indent=2,sort_keys=True)+'\n').encode())
                if file_sha256(current)!=expected:raise RecoveryConflict('Attachment connection record changed; no files changed')
            rollback=state.get('phase')=='rollback_prepared'
            run_id=state['rollback_run_id'] if rollback else state['run_id']
            receipt_id=state['rollback_receipt_id'] if rollback else state['receipt_id']
            record_root=contained(self.vault,state['record_root'])
            receipt=read_json(receipt_path(record_root,receipt_id))
            checkpoint=read_json(checkpoint_path(self.vault,run_id))
            integrity=receipt.get('content_sha256')==content_sha256({k:v for k,v in receipt.items() if k!='content_sha256'})
            terminal=bool(receipt and integrity and receipt.get('verdict')=='pass' and receipt.get('transaction',{}).get('transaction_id')==checkpoint.get('transaction_id') and checkpoint.get('phase') in {'backup_recorded','finalized'})
            if terminal:
                finalize_transaction(self.vault,run_id)
                _index_receipt_once(record_root,receipt)
                state['phase']='rolled_back' if rollback else 'finalized'
            else:
                if checkpoint:recover_transaction(self.vault,run_id)
                state['phase']='finalized' if rollback else 'recovered'
                run=read_json(record_root/'.wanderloots-llm-wiki/runtime/runs'/run_id/'run.json')
                recorder=RunRecorder(record_root,run)
                receipt=recorder.finalize('failed',['ORGANIZATION_RECOVERED'],transaction=read_json(checkpoint_path(self.vault,run_id)) or None,operation={'type':'organization_recovery','plan_id':plan_id,'rolled_back_attempt':rollback})
                _index_receipt_once(record_root,receipt)
            if terminal:state['receipt_ref']=str(receipt_path(record_root,receipt_id))
            atomic_write_json(self._control(plan_id),state)
            self._finish_connection_state(state)
            return state

    def _finish_connection_state(self,state):
        plan=state['plan']
        if plan['operation'] in LIBRARY_OPERATIONS:
            current=plan['plan_id'] if state['phase']=='finalized' else state.get('previous_mapping_plan_id')
            atomic_write_json(contained(self.vault,CONTROL+'/current.json'),{'plan_id':current})
        active=contained(self.vault,state['record_root'])/ACTIVE
        if read_json(active).get('plan_id')==plan['plan_id']:active.unlink(missing_ok=True)

    def rollback(self,plan_id,*,quiesced=False):
        state=self._state(plan_id)
        if state.get('plan',{}).get('operation')=='vault_rename':return self._rollback_vault_rename(state,quiesced=quiesced)
        with file_lock(self.vault,'organization'):
            return self._rollback(plan_id)

    def _rollback(self,plan_id):
        state=self._state(plan_id);checkpoint=read_json(checkpoint_path(self.vault,state['run_id']))
        if state.get('phase')=='rolled_back':return state
        if pending_organization(self.library):raise OrganizationError('Recover interrupted organization work first')
        if state.get('phase')!='finalized':raise OrganizationError('Only a completed organization operation can be rolled back')
        if state['plan']['operation'] in {'library_consolidation','library_relocation'}:
            for child in contained(self.vault,CONTROL).glob('*.json'):
                dependent=read_json(child)
                if dependent.get('phase')=='finalized' and dependent.get('plan',{}).get('operation')=='migration_cleanup' and dependent['plan'].get('mapping_plan_id')==plan_id:
                    raise OrganizationError('Undo reviewed cleanup '+dependent['plan']['plan_id']+' before undoing its migration')
        current_rel=CONTROL+'/current.json'
        if state['plan']['operation'] in LIBRARY_OPERATIONS:
            current=contained(self.vault,current_rel)
            expected=content_sha256((json.dumps({'plan_id':plan_id},indent=2,sort_keys=True)+'\n').encode())
            if file_sha256(current)!=expected:raise RecoveryConflict('Library connection record changed; no files changed')
        changes=[]
        for record in reversed(checkpoint['changes']):
            if record['operation'] in DIRECTORY_OPERATIONS:
                if state['plan']['operation']!='migration_cleanup' or record['operation']!='remove_empty_directory':raise RecoveryConflict('Unsupported directory rollback')
                if directory_metadata(contained(self.vault,record['path'])) is not None:raise RecoveryConflict('Later directory/file edit blocks cleanup rollback; no directories changed')
                changes.append({'operation':'restore_empty_directory','path':record['path'],'base_sha256':None,'directory_metadata':record['directory_metadata']})
                continue
            audit_change=self._rollback_recovery_index(state,checkpoint,record)
            if audit_change is not None:
                changes.append(audit_change)
                continue
            result_sha=record['result_sha256']
            if state['plan']['operation']=='library_consolidation' and record['path']==current_rel and record['operation']=='delete' and result_sha is None:
                # Finalization recreates this one host mapping after its reviewed
                # source was moved. Verify the exact owner; never ignore the file.
                planned=next((r for r in state['plan']['records'] if r['source']==current_rel),None)
                if (not planned or not planned['delete_source'] or not record['existed']
                        or planned['source_sha256']!=record['base_sha256']
                        or planned['target']!=state['plan']['destination']+'/'+current_rel
                        or state['plan']['path_mappings'].get(current_rel)!=planned['target']):
                    raise RecoveryConflict('Consolidation mapping ownership changed; no files changed')
                result_sha=expected
            target = contained(self.vault, record["path"])
            if file_sha256(target)!=result_sha or not file_mode_matches(target, record, "result"):
                raise RecoveryConflict('Later edit or permission change blocks rollback; no files changed')
            modes = {"base_mode": record["result_mode"], "result_mode": record["base_mode"]} if os.name != "nt" and "base_mode" in record else {}
            if record['existed']:
                backup=contained(self.vault,record['backup_ref']);payload=backup.read_bytes()
                if content_sha256(payload)!=record['base_sha256']:raise RecoveryConflict('Backup changed; no files changed')
                changes.append({'operation':'create' if result_sha is None else 'replace','path':record['path'],'base_sha256':result_sha,'content_base64':base64.b64encode(payload).decode(), **modes})
            else:changes.append({'operation':'delete','path':record['path'],'base_sha256':result_sha, **modes})
        record_root=contained(self.vault,state['record_root']);recorder=RunRecorder.start(record_root,'organization_rollback')
        state.update(phase='rollback_prepared',rollback_run_id=recorder.run_id,rollback_receipt_id=recorder.run['receipt_id'])
        atomic_write_json(self._control(plan_id),state)
        atomic_write_json(record_root/ACTIVE,{'plan_id':plan_id,'phase':'rollback_prepared'})
        result=apply_transaction(self.vault,recorder.run_id,changes,blocking=False,allowed_paths=[c['path'] for c in changes],defer_finalize=True)
        receipt=recorder.finalize('pass',['ORGANIZATION_ROLLED_BACK'],transaction={**result,'phase':'finalized'},operation={'type':'organization_rollback','plan_id':plan_id});_index_receipt_once(record_root,receipt)
        finalize_transaction(self.vault,recorder.run_id)
        state['phase']='rolled_back';atomic_write_json(self._control(plan_id),state);atomic_write_json(contained(self.vault,CONTROL+'/current.json'),{'plan_id':state.get('previous_mapping_plan_id')});(record_root/ACTIVE).unlink(missing_ok=True);return state


    def _rollback_recovery_index(self,state,checkpoint,record):
        """Retain exact, receipt-proven own recovery rows in a moved audit index."""
        root=contained(self.vault,state['record_root'])
        index_rel=receipt_index_path(root).relative_to(self.vault).as_posix()
        if (state['plan']['operation'] not in {'library_consolidation','library_relocation'}
                or record['path']!=index_rel or not state.get('rollback_run_id')):return None
        def refuse():raise RecoveryConflict('Rollback recovery audit proof changed; no files changed')
        def proof_json(path):
            try:
                raw=path.read_bytes();value=json.loads(raw)
                if not isinstance(value,dict) or raw!=(json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode():refuse()
                return value
            except (OSError,ValueError):refuse()
        if proof_json(self._control(state['plan']['plan_id']))!=state or proof_json(checkpoint_path(self.vault,state['run_id']))!=checkpoint:refuse()
        planned=next((r for r in state['plan']['records'] if r['target']==index_rel),None)
        old_root=state['plan']['old_library_relative']
        source_index=(old_root+'/' if old_root!='.' else '')+receipt_index_path(self.vault).relative_to(self.vault).as_posix()
        if (not planned or planned['source']!=source_index or state['plan']['path_mappings'].get(source_index)!=index_rel
                or not planned['delete_source'] or record['operation']!='create'
                or record['existed'] or record['base_sha256'] is not None
                or checkpoint.get('phase')!='finalized' or checkpoint.get('run_id')!=state['run_id']):refuse()
        try:
            prefix=contained(self.vault,record['stage_ref']).read_bytes()
            current=contained(self.vault,index_rel).read_bytes()
        except (OSError,ValueError,TypeError):refuse()
        if content_sha256(prefix)!=record['result_sha256'] or not prefix.endswith(b'\n') or not current.startswith(prefix):refuse()
        original=proof_json(receipt_path(root,state['receipt_id']))
        if (original.get('content_sha256')!=content_sha256({k:v for k,v in original.items() if k!='content_sha256'})
                or original.get('run_id')!=state['run_id'] or original.get('receipt_id')!=state['receipt_id']
                or original.get('verdict')!='pass' or original.get('reason_codes')!=['ORGANIZATION_APPLIED']
                or original.get('transaction')!=checkpoint
                or not isinstance(original.get('operation'),dict)
                or original['operation'].get('type')!=state['plan']['operation']
                or original['operation'].get('path_mappings')!=state['plan']['path_mappings']
                or original['operation'].get('plan_id')!=state['plan']['plan_id']):refuse()
        suffix=current[len(prefix):]
        if not suffix or len(suffix)>2_000_000:refuse()
        rows=suffix.splitlines(keepends=True)
        if len(rows)>1000:refuse()
        seen=set();last=None
        for raw in rows:
            try:row=json.loads(raw)
            except ValueError:refuse()
            if not isinstance(row,dict) or raw!=(canonical_json(row)+'\n').encode():refuse()
            run_id=row.get('run_id');receipt_id=row.get('receipt_id')
            if (not isinstance(run_id,str) or not re.fullmatch(r'run_[a-f0-9]{32}',run_id)
                    or not isinstance(receipt_id,str) or not re.fullmatch(r'receipt_[a-f0-9]{32}',receipt_id)
                    or run_id in seen or receipt_id in seen):refuse()
            receipt=proof_json(receipt_path(root,receipt_id));recovery=proof_json(checkpoint_path(self.vault,run_id))
            run=proof_json(contained(root,'.wanderloots-llm-wiki/runtime/runs/'+run_id+'/run.json'))
            operation=receipt.get('operation')
            projection={k:receipt.get(k) for k in ['receipt_id','run_id','finished_at','verdict','reason_codes']}
            if (receipt.get('content_sha256')!=content_sha256({k:v for k,v in receipt.items() if k!='content_sha256'})
                    or projection!=row or receipt.get('verdict')!='failed' or receipt.get('reason_codes')!=['ORGANIZATION_RECOVERED']
                    or not isinstance(operation,dict) or set(operation)!={'type','plan_id','rolled_back_attempt'}
                    or operation.get('type')!='organization_recovery' or operation.get('plan_id')!=state['plan']['plan_id']
                    or operation.get('rolled_back_attempt') is not True
                    or receipt.get('transaction')!=recovery or recovery.get('phase')!='recovered' or recovery.get('run_id')!=run_id
                    or recovery.get('recovery_action')!='compensated'
                    or not isinstance(recovery.get('transaction_id'),str) or not re.fullmatch(r'txn_[a-f0-9]{24}',recovery['transaction_id'])
                    or not isinstance(recovery.get('allowlisted_paths'),list) or index_rel not in recovery['allowlisted_paths']
                    or run.get('run_id')!=run_id or run.get('receipt_id')!=receipt_id or run.get('goal')!='organization_rollback'
                    or run.get('started_at')!=receipt.get('started_at')):refuse()
            records=[r for r in recovery.get('changes',[]) if r.get('path')==index_rel]
            if len(records)!=1:refuse()
            prior=records[0];base=content_sha256(prefix)
            if (not prior.get('existed') or prior.get('base_sha256')!=base
                    or prior.get('operation') not in {'delete','replace'}
                    or prior.get('result_sha256')!=(None if prior['operation']=='delete' else base)):refuse()
            if prior.get('backup_ref') and file_sha256(contained(self.vault,prior['backup_ref']))!=base:refuse()
            if prior['operation']=='replace':
                try:staged=contained(self.vault,prior['stage_ref']).read_bytes()
                except (OSError,ValueError,TypeError):refuse()
                if staged!=prefix:refuse()
            prefix+=raw;seen.update([run_id,receipt_id]);last=(run_id,receipt_id)
        if last!=(state['rollback_run_id'],state.get('rollback_receipt_id')):refuse()
        # A no-op replacement binds every retained byte into the next canonical
        # transaction. Compensation and success both keep all failed audit rows.
        return {'operation':'replace','path':index_rel,'base_sha256':content_sha256(current),'content_base64':base64.b64encode(current).decode()}


def contained_library_base(text: str, library_relative: str) -> str:
    pattern=re.compile(r'(file\.(?:inFolder|path\.startsWith)\(["\'])([^"\']+)(["\']\))')
    return pattern.sub(lambda match: match.group(1)+library_relative+'/'+match.group(2)+match.group(3) if match.group(2).split('/')[0] in {'Raw','Review','Wiki'} else match.group(0),text)


def pending_organization(root: Path) -> list:
    """Read known structural journals only; never scan human notes."""
    active=read_json(root/ACTIVE)
    if active:return [active]
    locations=resolve_locations(root)
    if locations.library_only:return []
    directory=contained(locations.vault_root,CONTROL)
    if not directory.is_dir():return []
    pending=[]
    for path in sorted(directory.glob('*.json')):
        if path.name=='current.json':continue
        if path.is_symlink():raise OrganizationError('Symlink organization journal')
        state=read_json(path)
        if state.get('phase') in {'prepared','rollback_prepared'}:
            pending.append({'plan_id':path.stem,'phase':state['phase']})
    return pending


def _git_boundary(vault):
    try:
        result=subprocess.run(['git','-C',str(vault),'rev-parse','--show-toplevel'],capture_output=True,text=True,timeout=5)
    except (OSError,subprocess.TimeoutExpired):return 'unavailable' if (vault/'.git').exists() else None
    if result.returncode:return {'root':None,'invalid_marker':True,'consolidation_supported':False} if (vault/'.git').exists() else None
    return {'root':result.stdout.strip(),'worktree_marker':(vault/'.git').is_file(),'consolidation_supported':False}


def _managed_classification(relative, data, manifest):
    """Recognize declared assets/data; folder names never authorize arbitrary notes."""
    if relative==LOCATION_REL:return None
    if Path(relative).name=='.gitkeep' and not data.strip():return None
    entry=next((e for e in manifest.get('entries',[]) if e.get('path')==relative),None)
    if entry:
        if entry.get('classification')=='kit_owned' and entry.get('sha256') and content_sha256(data)!=entry['sha256']:
            if relative=='LLM Wiki Home.md' and entry.get('outside_status_sha256'):
                from .upgrade import _without_home_status
                body=_without_home_status(data.decode())
                if body is not None and content_sha256(body.encode())==entry['outside_status_sha256']:return None
            return 'customized kit asset; manual compatibility review required'
        return None
    if relative.startswith('.wanderloots-llm-wiki/durable/'):
        return None
    if relative.startswith(('bundled-components/','.wanderloots-products/')):
        return None
    if relative.startswith(('Raw/','Review/','Wiki/')):
        if Path(relative).suffix.lower()!='.md':
            return None if Path(relative).suffix.lower() in ASSETS or Path(relative).name in {'catalog.jsonl','.gitkeep'} else 'unrecognized managed data; preserve in place and repair manually'
        from .frontmatter import parse_frontmatter
        try:metadata,_=parse_frontmatter(data.decode())
        except (ValueError,UnicodeDecodeError):return 'unrecognized Markdown; manual classification required'
        if relative.startswith('Raw/') and any(k in metadata for k in ('ContentType','source_url','Reference','Title')):return None
        if relative.startswith('Wiki/') and 'topics' in metadata and 'sources' in metadata:return None
        if relative.startswith('Review/') and any(k in metadata for k in ('case_id','review_case_id','proposal_id')):return None
    return 'unrecognized or mixed content; folder name alone does not authorize consolidation'


def _mapped_manifest(data, hashes, home_outside=None, *, user_owned_ignore=False):
    value=json.loads(data)
    for entry in value.get('entries',[]):
        if user_owned_ignore and entry.get('path')=='.gitignore':entry.update(classification='user_owned',merge_policy='preserve',sha256=None)
        if entry.get('path') in hashes:entry['sha256']=hashes[entry['path']]
        if entry.get('path')=='LLM Wiki Home.md' and home_outside is not None:entry['outside_status_sha256']=home_outside
    return (json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode()


def remap_library_base(text, old_relative, new_relative):
    pattern=re.compile(r'(file\.(?:inFolder|path\.startsWith)\(["\'])([^"\']+)(["\']\))')
    def replace(match):
        path=match.group(2)
        logical=path if old_relative=='.' else path[len(old_relative)+1:] if path.startswith(old_relative+'/') else None
        if logical and logical.split('/')[0] in {'Raw','Review','Wiki'}:return match.group(1)+new_relative+'/'+logical+match.group(3)
        return match.group(0)
    return pattern.sub(replace,text)


def _policy_denial(policy,path,*,mutation=False):
    for rule in policy['knowledge_systems']['protections']:
        if rule.get('enabled',True) and rule['effect'] in ({'no_read','no_write'} if mutation else {'no_read'}) and any(_within(path,scope) for scope in rule['roots']):
            # Selected metadata is not opened to bypass a folder exclusion.
            return rule['effect']
    return None


def _metadata_library_files(library,policy,prefix):
    files=[]
    from .molecular import DEFAULT_ROOT
    values=policy.get('user_settings',{})
    inactive=[DEFAULT_ROOT if values.get('molecular_zettelkasten_root','inherit')=='inherit' else values['molecular_zettelkasten_root'],*values.get('molecular_discovery_roots',[])] if values.get('molecular_zettelkasten','off')=='off' else []
    for current,dirs,names in os.walk(library,followlinks=False):
        current=Path(current)
        dirs[:]=[name for name in sorted(dirs) if not (current/name).is_symlink() and name not in {'.flow-env','.git','__pycache__'} and not (name=='runtime' and current.name=='.wanderloots-llm-wiki') and not any(_within((current/name).relative_to(library).as_posix(),scope) for scope in inactive) and not _policy_denial(policy,prefix+'/'+(current/name).relative_to(library).as_posix())]
        for name in sorted(names):
            path=current/name
            if path.is_symlink():raise OrganizationError('Symlink Library metadata mapping')
            rel=path.relative_to(library).as_posix()
            if _policy_denial(policy,prefix+'/'+rel):continue
            files.append(rel)
            if len(files)>2000:raise OrganizationError('Select a smaller Library mapping')
    return files


def _render_component_garden(library,policy,library_relative,destination,home,template_folder):
    """Transform the existing verified static pack; never inspect an installed Garden."""
    from garden_component import stage_garden,asset_map,configuration,rendered_paths,VERSION
    import tempfile
    relative='.wanderloots-products/components/digital-garden-v1'
    if _policy_denial(policy,relative if library_relative=='.' else library_relative+'/'+relative):raise OrganizationError('Bundled component is excluded from reading')
    bundle=contained(library,relative);_require_hydrated(bundle/'kit-manifest.json');manifest=read_json(bundle/'kit-manifest.json')
    if manifest.get('product_id')!='digital-garden-v1' or manifest.get('component_version')!=VERSION or manifest.get('complete') is not True or manifest.get('file_count')!=len(asset_map())+1:raise OrganizationError('The verified complete Garden starter is unavailable; use the packaged Library kit')
    expected=asset_map();entries=manifest.get('entries',[])
    if len(entries)!=len(expected) or {e.get('source_path') for e in entries}!=set(expected.values()):raise OrganizationError('Garden starter inventory changed')
    configured_paths=rendered_paths(configuration(manifest.get('configuration')))
    if any(entry['path']!=configured_paths[path] for path,source in expected.items() for entry in entries if entry['source_path']==source):raise OrganizationError('Garden starter paths changed')
    by_source={e['source_path']:e for e in entries}
    def read(source):
        entry=by_source[source];path=contained(bundle,entry['path']);_require_hydrated(path)
        if path.stat().st_size>1_000_000:raise OrganizationError('Garden starter asset exceeds the bounded size')
        data=path.read_bytes()
        if content_sha256(data)!=entry.get('sha256'):raise OrganizationError('Garden starter hash changed; restore the exact packaged component')
        return data
    roots=[destination];excluded=['Raw','Review','Wiki','Schema','Sessions','Records/Flowcast']
    if library_relative!='.':excluded=[library_relative,'Sessions','Records/Flowcast']
    values={**manifest['configuration'],'garden_folder':destination,'template_folder':template_folder,'examples_folder':destination+'/Examples','home_path':home,'base_path':destination+'/Garden.base','topics_folder':destination+'/Topics','sources_folder':destination+'/Sources','source_roots':[destination+'/Sources'],'garden_roots':roots,'topic_roots':roots,'idea_roots':roots,'capture_roots':roots,'excluded_roots':excluded}
    with tempfile.TemporaryDirectory(prefix='library-garden-starter-') as temporary:
        stage=Path(temporary);rendered=stage_garden(stage,read,source_commit=manifest['source_commit'],values=values,source_values=manifest['configuration'],source_slots={e['source_path']:e.get('render_slots',[]) for e in entries})
        payloads={}
        for entry in rendered['entries']:
            rel=entry['path'];target=destination+'/README.md' if rel=='README.md' else destination+'/LICENSE' if rel=='LICENSE' else rel
            payloads[target]=(stage/rel).read_bytes();entry['path']=target
        payloads[destination+'/kit-manifest.json']=(json.dumps(rendered,indent=2)+'\n').encode()
    return payloads,manifest['component_version']


def _require_hydrated(path):
    info=path.stat()
    if getattr(info,'st_flags',0)&getattr(stat,'UF_DATALESS',0x40000000) or getattr(info,'st_file_attributes',0)&(0x1000|0x40000|0x400000):raise OrganizationError('Offline placeholder; hydrate the selected Library before reconnecting')


def _index_receipt_once(root,receipt):
    index=receipt_index_path(root)
    if index.is_file():
        for line in index.read_text().splitlines():
            if line.strip() and json.loads(line).get('receipt_id')==receipt['receipt_id']:return
    index_receipt(root,receipt,project_member_surfaces=False)
