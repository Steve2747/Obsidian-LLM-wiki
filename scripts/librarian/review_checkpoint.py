"""Explicit completion of one unchanged finalized, uncheckpointed Review queue.

The historical receipt stays immutable. Its null parent is never inferred.
Only a new, prospectively bound scoped checkpoint and repair receipt are made.
"""
from __future__ import annotations
import json
import re
import subprocess
from pathlib import Path

from .contracts import content_sha256, canonical_json
from .git_backend import (GitCheckpointError, _git, _identity_env, _reconcile_user_index,
                          checkpoint_paths, create_checkpoint_commit,
                          create_receipt_checkpoint, repository_parent)
from .locations import resolve_locations
from .logs import index_receipt
from .organization_git import consolidation_boundary
from .paths import (RUNTIME_DIR, DURABLE_REVIEW_CASES_DIR, DURABLE_REVIEW_CASES_INDEX,
                    DURABLE_SOURCE_INDEX, checkpoint_path, receipt_path,
                    receipt_index_path, run_root)
from .proposals import validate_proposal
from .runs import RunRecorder, utc_now, new_id
from .settings import load_effective_policy
from .storage import atomic_write_json, file_lock, read_json, resolve_relative
from .transactions import (RecoveryConflict, InjectedCrash, apply_transaction,
                           file_sha256, record_git_commit, finalize_transaction, recover_transaction)


def _refuse(message):
    raise RecoveryConflict(message + '; no queue bytes or historical receipt were changed')


def _id(value, kind):
    if not isinstance(value, str) or not re.fullmatch(kind + r'_[a-f0-9]{32}', value):
        _refuse('Invalid ' + kind + ' identifier')
    return value


def journal_path(root, receipt_id):
    return root / RUNTIME_DIR / 'review-checkpoint-completion' / (_id(receipt_id, 'receipt') + '.json')


def _json(path):
    value = read_json(path)
    if not isinstance(value, dict) or not value:
        _refuse('Missing or invalid proof: ' + str(path.name))
    return value


def _receipt(path):
    value = _json(path)
    if value.get('content_sha256') != content_sha256({k:v for k,v in value.items() if k!='content_sha256'}):
        _refuse('Receipt integrity changed')
    return value


def _entry(root, revision, rel):
    rows = _git(root, ['ls-tree', revision, '--', rel]).stdout.strip()
    if not rows:
        return None
    metadata, name = rows.split('\t', 1)
    mode, kind, oid = metadata.split()
    if kind != 'blob' or name != rel or mode != '100644':
        _refuse('Unsupported Git entry: ' + rel)
    return [mode, oid]


def _blob(root, entry):
    if entry is None:
        return None
    result = subprocess.run(['git','-C',str(root),'cat-file','blob',entry[1]],capture_output=True,check=False)
    if result.returncode:
        raise GitCheckpointError('Git could not read the proved tree blob')
    return result.stdout


def _index(vault):
    flags = {row[2:]:row[0] for row in _git(vault,['ls-files','-v','-z']).stdout.split('\0') if row}
    rows = {}
    for row in _git(vault,['ls-files','--stage','-z']).stdout.split('\0'):
        if not row:continue
        metadata, path = row.split('\t',1); mode, oid, stage = metadata.split()
        if stage != '0' or flags.get(path) != 'H':_refuse('Unsupported selected or unrelated index state')
        rows[path] = [mode,oid]
    return rows


def _refs(vault):
    return {name:oid for oid,name in (row.split(' ',1) for row in _git(vault,['show-ref','--head']).stdout.splitlines())}


def _identity(root):
    env=_identity_env(root,root/RUNTIME_DIR/'caches'/'identity-read-only-index')
    return [_git(root,['var',key],env=env).stdout.strip().rsplit(' ',2)[0]
            for key in ['GIT_AUTHOR_IDENT','GIT_COMMITTER_IDENT']]


def _byte_faithful(root,paths):
    if _git(root,['config','--get','core.autocrlf'],check=False).stdout.strip().lower() not in {'','false'}:_refuse('Git text normalization is unsupported for byte-exact recovery')
    attrs=_git(root,['check-attr','-z','filter','working-tree-encoding','text','eol','ident','--',*paths]).stdout.split('\0')
    if any(v not in {'unspecified','unset'} for v in attrs[2::3] if v):_refuse('Git attributes/filters changed or are unsupported')


def _row(receipt):
    return {key:receipt[key] for key in ['receipt_id','run_id','finished_at','verdict','reason_codes']}


def _inputs(root, rid):
    original_path = receipt_path(root, rid); original = _receipt(original_path)
    if (original.get('receipt_id') != rid or original.get('verdict') != 'held'
            or original.get('operation') is not None
            or original.get('git') != {'status':'unavailable','expected_parent':None,'resulting_commit':None,'paths':[]}):
        _refuse('Only an ordinary finalized uncheckpointed held Review queue is supported')
    run_id = _id(original.get('run_id'),'run')
    tx = _json(checkpoint_path(root,run_id))
    if (tx != original.get('transaction') or tx.get('phase') != 'finalized'
            or tx.get('expected_parent') is not None or tx.get('resulting_commit') is not None
            or tx.get('run_id')!=run_id or tx.get('recovery_action') is not None):
        _refuse('Original finalized transaction proof changed')
    cid, pid = original.get('case_id'), original.get('proposal_id')
    if not isinstance(cid,str) or not re.fullmatch(r'case_[a-f0-9]{20}',cid):_refuse('Unsupported Review case')
    if not isinstance(pid,str) or not re.fullmatch(r'proposal_[a-f0-9]{24}',pid):_refuse('Unsupported proposal')
    base = f'{DURABLE_REVIEW_CASES_DIR}/{cid}'
    required = {base+'/case.json',base+'/proposals/'+pid+'/proposal.json',base+'/proposals/'+pid+'/validation.json',DURABLE_REVIEW_CASES_INDEX,DURABLE_SOURCE_INDEX,'Wiki/log.md'}
    records = tx.get('changes',[])
    if (len(records)!=6 or {r.get('path') for r in records}!=required
            or set(tx.get('allowlisted_paths',[]))!=required or set(original.get('affected_paths',[]))!=required):
        _refuse('Queue transaction scope is unsupported or ambiguous')
    if tx.get('base_hashes')!={r['path']:r.get('base_sha256') for r in records} or tx.get('result_hashes')!={r['path']:r.get('result_sha256') for r in records}:_refuse('Transaction hash maps changed')
    evidence = {original_path.relative_to(root).as_posix():file_sha256(original_path)}
    for record in records:
        rel = record['path']; current = resolve_relative(root,rel)
        if (record.get('operation') not in {'create','replace'} or not record.get('applied')
                or record.get('mutation_pending') or file_sha256(current)!=record.get('result_sha256')):
            _refuse('Queue result changed: '+rel)
        stage = resolve_relative(root,record.get('stage_ref',''))
        if not record['stage_ref'].startswith(f'{RUNTIME_DIR}/staging/{run_id}/') or file_sha256(stage)!=record['result_sha256']:
            _refuse('Queue staged proof changed: '+rel)
        evidence[record['stage_ref']] = file_sha256(stage)
        if record.get('existed'):
            backup = record.get('backup_ref')
            if (not isinstance(backup,str) or not backup.startswith(f'{RUNTIME_DIR}/pending-backups/{tx["transaction_id"]}/')
                    or record.get('base_sha256') is None or file_sha256(resolve_relative(root,backup))!=record['base_sha256']):
                _refuse('Queue base/backup proof changed: '+rel)
            evidence[backup] = record['base_sha256']
        elif record.get('base_sha256') is not None or record.get('backup_ref') is not None:
            _refuse('Queue create proof changed')
    case = _json(resolve_relative(root,base+'/case.json'))
    if (case.get('case_id')!=cid or case.get('case_revision')!=1 or case.get('status')!='awaiting_review'
            or case.get('decision') is not None or case.get('proposal_revisions')!=[pid]
            or (case.get('payload') or {}).get('proposal_id')!=pid):
        _refuse('The initial pending Review case changed')
    if case.get('etag')!=content_sha256({k:v for k,v in case.items() if k!='etag'}):_refuse('Case ETag integrity changed')
    proposal = _json(resolve_relative(root,base+'/proposals/'+pid+'/proposal.json'))
    validation = _json(resolve_relative(root,base+'/proposals/'+pid+'/validation.json'))
    if proposal.get('proposal_id')!=pid or not validation.get('valid') or validation.get('issues'):
        _refuse('Only a valid unchanged Wiki proposal can be checkpointed')
    current_validation = validate_proposal(root,proposal)
    if (not current_validation.get('valid') or (current_validation.get('proposal') or {}).get('proposal_id')!=pid):
        _refuse('Current source, target, proposal or access validation failed')
    # A held approval can leave an immutable, unindexed zero-side-effect
    # receipt. Bind it as evidence but never add it to the commit scope.
    candidates=_git(root,['ls-files','--others','--exclude-standard','--',receipt_path(root,rid).parent.relative_to(root).as_posix()]).stdout.splitlines()
    if len(candidates)>1000:_refuse('Untracked audit set exceeds the bounded proof budget')
    for rel in candidates:
        if rel in evidence or not re.fullmatch(r'.*/receipt_[a-f0-9]{32}\.json',rel):continue
        value=read_json(resolve_relative(root,rel))
        if value.get('case_id')!=cid or value.get('reason_codes')!=['GIT_STATE_UNSAFE']:continue
        audit=_receipt(resolve_relative(root,rel));audit_tx=audit.get('transaction') or {}
        if (audit.get('verdict')!='held' or audit.get('proposal_id') is not None or audit.get('affected_paths')
                or audit.get('git') is not None or audit.get('operation') is not None
                or audit_tx.get('allowlisted_paths') or audit_tx.get('completed_side_effects') or audit_tx.get('phase')!='finalized'):
            _refuse('Held approval audit has unproved side effects')
        evidence[rel]=file_sha256(resolve_relative(root,rel))
    guards = {rel:file_sha256(resolve_relative(root,rel)) for rel in proposal.get('source_refs',[])}
    guards.update({target['path']:file_sha256(resolve_relative(root,target['path'])) for target in proposal.get('base_targets',[])})
    return original, tx, case, evidence, guards


def preview_queue_checkpoint(root: Path, receipt_id: str, *, repair_identity=None):
    root = root.resolve();rid=_id(receipt_id,'receipt');policy=load_effective_policy(root)
    if not policy['git']['enabled'] or not policy['git']['path_restricted_commits']:_refuse('Scoped Git must be enabled')
    parent=repository_parent(root)
    if parent is None:_refuse('A current paired standalone Git repository is required')
    locations=resolve_locations(root)
    if locations.library_root!=root or locations.library_relative=='.' or not locations.library_id:_refuse('A paired contained Library is required')
    boundary=consolidation_boundary(locations.vault_root,allow_dirty=True)
    if not boundary.get('consolidation_supported'):_refuse(boundary.get('reason','Unsupported repository'))
    original, tx, case, evidence, guards=_inputs(root,rid)
    prefix=locations.library_relative+'/'
    index=_index(locations.vault_root);paths={r['path']:r['result_sha256'] for r in tx['changes']}
    for record in tx['changes']:
        rel=record['path'];entry=_entry(root,parent,rel);body=_blob(root,entry)
        if (content_sha256(body) if body is not None else None)!=record['base_sha256'] or index.get(prefix+rel)!=entry:
            _refuse('Current HEAD/index is not the original transaction base: '+rel)
    paths[receipt_path(root,rid).relative_to(root).as_posix()]=file_sha256(receipt_path(root,rid))
    # Only the original immutable queue receipt may be a new index row. Other
    # failed audit receipts stay untouched; unrelated rows are never staged.
    index_rel=receipt_index_path(root).relative_to(root).as_posix();head_index=_blob(root,_entry(root,parent,index_rel)) or b'';current=receipt_index_path(root).read_bytes()
    if index.get(prefix+index_rel)!=_entry(root,parent,index_rel) or not current.startswith(head_index):_refuse('Receipt index base changed')
    suffix=current[len(head_index):]
    if suffix!=(canonical_json(_row(original))+'\n').encode():_refuse('Unproved receipt index rows; no general receipt checkpoint repair')
    paths[index_rel]=content_sha256(current)
    if set(checkpoint_paths(root,paths))!=set(paths):_refuse('A required checkpoint path is ignored')
    if _git(root,['config','--get','core.autocrlf'],check=False).stdout.strip().lower() not in {'','false'}:_refuse('Git text normalization is unsupported for this byte-exact repair')
    attrs=_git(root,['check-attr','-z','filter','working-tree-encoding','text','eol','ident','--',*paths]).stdout.split('\0')
    if any(value not in {'unspecified','unset'} for value in attrs[2::3] if value):_refuse('Git attributes/filters are unsupported for this byte-exact repair')
    repair_identity=_id(repair_identity or new_id('repair'),'repair')
    intent_rel=f'.wanderloots-llm-wiki/durable/recovery/queue-checkpoints/{repair_identity}.json'
    if (resolve_relative(root,intent_rel).exists() or _entry(root,parent,intent_rel) is not None
            or index.get(prefix+intent_rel) is not None):_refuse('Recovery intent identity already exists')
    if _git(root,['check-ignore','-q','--',intent_rel],check=False).returncode==0:_refuse('Recovery intent is ignored')
    attrs=_git(root,['check-attr','-z','filter','working-tree-encoding','text','eol','ident','--',intent_rel]).stdout.split('\0')
    if any(v not in {'unspecified','unset'} for v in attrs[2::3] if v):_refuse('Intent Git normalization is unsupported')
    protected=boundary['protected']
    plan={'operation':'review_queue_checkpoint_completion','repair_identity':repair_identity,'root':str(root),'receipt_id':rid,'original_receipt_sha256':file_sha256(receipt_path(root,rid)),
          'original_transaction_sha256':file_sha256(checkpoint_path(root,original['run_id'])),'original_parent':None,'current_parent':parent,
          'library_id':locations.library_id,'library_relative':locations.library_relative,'locations_sha256':[file_sha256(root/'.wanderloots-llm-wiki/locations.json'),file_sha256(locations.vault_root/'.wanderloots-llm-wiki/locations.json')],'git':protected,'refs':_refs(locations.vault_root),'index':index,
          'case_id':case['case_id'],'case_revision':case['case_revision'],'case_etag':case['etag'],'evidence':evidence,'guards':guards,
          'policy_sha256':content_sha256(policy),'git_identity':_identity(root),'paths':paths,'old_receipt_index_sha256':content_sha256(current),
          'effects':'Commit only proved queue/audit bytes and a new repair receipt; no case edit, approval or Wiki admission'}
    basis=content_sha256(plan)
    intent={'operation':'review_queue_checkpoint_completion_intent','repair_identity':repair_identity,
            'of_receipt':rid,'original_receipt_sha256':plan['original_receipt_sha256'],
            'prospective_parent':parent,'case_id':case['case_id'],'case_revision':case['case_revision'],
            'case_etag':case['etag'],'preview_basis_sha256':basis}
    payload=json.dumps(intent,ensure_ascii=False,indent=2,sort_keys=True)+'\n'
    plan['intent']={'path':intent_rel,'content':payload,'sha256':content_sha256(payload)}
    plan['plan_id']=content_sha256(plan);return plan


def _save(path,state):
    state['state_sha256']=content_sha256({k:v for k,v in state.items() if k!='state_sha256'});atomic_write_json(path,state)


def _refs_after(plan, commits):
    refs=dict(plan['refs']);branch=plan['git']['head_ref']
    refs['HEAD']=commits[-1];refs[branch]=commits[-1];return refs


def _verify_commit(root, commit, parent, hashes, run_id, receipt_id, mode, identity):
    if _git(root,['show','-s','--format=%P',commit]).stdout.strip()!=parent:return False
    message=_git(root,['show','-s','--format=%B',commit]).stdout
    expected=f'llm-wiki: run {run_id} — apply {len(hashes)}\n\nReceipt: {receipt_id}\nMode: {mode}\nVerdict: pass'
    if message.rstrip('\n')!=expected:return False
    actor=_git(root,['show','-s','--format=%an%n%ae%n%cn%n%ce',commit]).stdout.splitlines()
    if len(actor)!=4 or [f'{actor[0]} <{actor[1]}>',f'{actor[2]} <{actor[3]}>']!=identity:return False
    vault=Path(_git(root,['rev-parse','--show-toplevel']).stdout.strip())
    changed={p for p in _git(vault,['diff-tree','--no-commit-id','--name-only','-z','-r',commit]).stdout.split('\0') if p}
    # diff-tree names are repository-relative even from a contained cwd.
    prefix=_git(root,['rev-parse','--show-prefix']).stdout.strip()
    expected_changed={prefix+rel for rel,h in hashes.items() if (blob:=_blob(root,_entry(root,parent,rel))) is None or content_sha256(blob)!=h}
    if changed!=expected_changed:return False
    return all((data:=_blob(root,_entry(root,commit,rel))) is not None and content_sha256(data)==h for rel,h in hashes.items())


def _check_retry(root,plan,state,head):
    _byte_faithful(root,[*plan['paths'],plan['intent']['path']])
    if _identity(root)!=plan['git_identity']:_refuse('Effective Git commit identity changed')
    original,tx,case,evidence,guards=_inputs(root,plan['receipt_id'])
    if (file_sha256(receipt_path(root,plan['receipt_id']))!=plan['original_receipt_sha256']
            or file_sha256(checkpoint_path(root,original['run_id']))!=plan['original_transaction_sha256']
            or evidence!=plan['evidence'] or guards!=plan['guards'] or case['etag']!=plan['case_etag']
            or content_sha256(load_effective_policy(root))!=plan['policy_sha256']):_refuse('Preview inputs changed')
    locations=resolve_locations(root)
    if (locations.library_id!=plan['library_id'] or locations.library_relative!=plan['library_relative']
            or [file_sha256(root/'.wanderloots-llm-wiki/locations.json'),file_sha256(locations.vault_root/'.wanderloots-llm-wiki/locations.json')]!=plan['locations_sha256']):_refuse('Paired discovery changed')
    boundary=consolidation_boundary(locations.vault_root,allow_dirty=True)
    if not boundary.get('consolidation_supported'):_refuse('Repository is no longer supported')
    for key,value in plan['git'].items():
        if key not in {'head','refs_sha256','index_sha256'} and boundary['protected'].get(key)!=value:_refuse('Repository identity/configuration changed')
    allowed=([state['content_commit']] if state.get('content_commit') else [])+([state['terminal_commit']] if state.get('terminal_commit') else [])
    if (state.get('content_commit') and head not in allowed) or (not state.get('content_commit') and head!=plan['current_parent']):_refuse('HEAD is not the preview or proved own commit')
    expected_refs=plan['refs'] if head==plan['current_parent'] else _refs_after(plan,[head])
    if _refs(locations.vault_root)!=expected_refs:_refuse('Git refs changed')
    owned=set(plan['paths'])|{plan['intent']['path'],receipt_path(root,state['receipt_id']).relative_to(root).as_posix()}
    current_index=_index(locations.vault_root);prefix=plan['library_relative']+'/'
    outside=lambda rows:{p:v for p,v in rows.items() if p not in {prefix+r for r in owned}}
    if outside(current_index)!=outside(plan['index']):_refuse('Unrelated index state changed after preview')
    for rel in owned:
        value=current_index.get(prefix+rel);before=plan['index'].get(prefix+rel);after=_entry(root,head,rel)
        if value not in (before,after):_refuse('Selected index state is not a proved own transition')


def complete_queue_checkpoint(root: Path, plan: dict, plan_id: str, *, fail_after=None):
    root=root.resolve()
    if (plan.get('plan_id')!=plan_id or content_sha256({k:v for k,v in plan.items() if k!='plan_id'})!=plan_id
            or plan.get('operation')!='review_queue_checkpoint_completion' or plan.get('root')!=str(root)):_refuse('Exact confirmed recovery plan is required')
    path=journal_path(root,plan['receipt_id'])
    with file_lock(root,'review-checkpoint-completion'):
        state=read_json(path)
        if state and state.get('plan')!=plan and state.get('phase')=='compensated':
            if preview_queue_checkpoint(root,plan['receipt_id'],repair_identity=plan['repair_identity'])!=plan:_refuse('Fresh recovery preview is stale')
            old=path.with_name(state['plan']['repair_identity']+'.closed.json')
            if old.exists() and _json(old)!=state:_refuse('Closed recovery journal changed')
            if not old.exists():atomic_write_json(old,state)
            state={}
        if not state:
            if preview_queue_checkpoint(root,plan['receipt_id'],repair_identity=plan['repair_identity'])!=plan:_refuse('Recovery preview is stale')
            recorder=RunRecorder.start(root,'complete unchanged Review queue Git checkpoint',scope={'eligible_inputs':[receipt_path(root,plan['receipt_id']).relative_to(root).as_posix()],'targets':[],'explicit_exclusions':['queued file mutation','Wiki admission','human staging'],'queue_checkpoint_completion':plan['receipt_id'],'queue_checkpoint_intent':plan['intent']})
            recorder.set_expected_git_parent(plan['current_parent'])
            state={'plan':plan,'run_id':recorder.run_id,'receipt_id':recorder.run['receipt_id'],'phase':'prepared'};_save(path,state)
        if state.get('state_sha256')!=content_sha256({k:v for k,v in state.items() if k!='state_sha256'}) or state.get('plan')!=plan:_refuse('Recovery journal changed')
        run_id=_id(state['run_id'],'run');repair_id=_id(state['receipt_id'],'receipt');recorder=RunRecorder(root,_json(run_root(root,run_id)/'run.json'))
        intent=plan['intent'];commit_paths={**plan['paths'],intent['path']:intent['sha256']}
        cp=read_json(checkpoint_path(root,run_id))
        if cp.get('phase')=='recovered' or state.get('phase')=='compensated':
            if repository_parent(root)!=plan['current_parent'] or resolve_relative(root,intent['path']).exists():_refuse('Compensated attempt changed')
            state['phase']='compensated';_save(path,state)
            return {'ok':False,'held':True,'reason':'Only the owned intent was compensated; no queue checkpoint was committed. Obtain and confirm a fresh preview.','queue_unchanged':True,'run_id':run_id}
        if not cp:
            cp=apply_transaction(root,run_id,[{'operation':'create','path':intent['path'],'base_sha256':None,'content':intent['content']}],allowed_paths=[intent['path']],expected_git_parent=plan['current_parent'],defer_finalize=True,fail_after_phase='change:1' if fail_after=='intent' else None)
        if (len(cp.get('changes',[]))!=1 or cp['changes'][0].get('path')!=intent['path']
                or cp['changes'][0].get('operation')!='create' or cp['changes'][0].get('existed')
                or cp['changes'][0].get('result_sha256')!=intent['sha256']
                or cp.get('expected_parent')!=plan['current_parent']):_refuse('Repair intent checkpoint changed')
        if cp['phase'] not in {'backup_recorded','committed','finalized'}:
            recover_transaction(root,run_id)
            state['phase']='compensated';_save(path,state)
            return {'ok':False,'held':True,'reason':'Only the interrupted owned intent was compensated; confirm a fresh preview.','queue_unchanged':True,'run_id':run_id}
        if file_sha256(resolve_relative(root,intent['path']))!=intent['sha256']:_refuse('Owned intent changed')
        head=repository_parent(root)
        if not state.get('content_commit') and head!=plan['current_parent']:
            if not _verify_commit(root,head,plan['current_parent'],commit_paths,run_id,repair_id,'review_queue_checkpoint_completion',plan['git_identity']):_refuse('HEAD changed after preview')
            state['content_commit']=head;_save(path,state)
        if state.get('content_commit') and head!=state['content_commit'] and not state.get('terminal_commit'):
            candidate_path=receipt_path(root,repair_id)
            if candidate_path.is_file():
                candidate=_receipt(candidate_path);index_rel=receipt_index_path(root).relative_to(root).as_posix()
                old=_blob(root,_entry(root,state['content_commit'],index_rel))
                hashes={candidate_path.relative_to(root).as_posix():file_sha256(candidate_path),index_rel:content_sha256(old+(canonical_json(_row(candidate))+'\n').encode())}
                if _verify_commit(root,head,state['content_commit'],hashes,run_id,repair_id,'receipt',plan['git_identity']):
                    state['terminal_commit']=head;_save(path,state)
        _check_retry(root,plan,state,head)
        if not state.get('content_commit'):
            with file_lock(root,'apply'),file_lock(root,'receipt-index'):
                _check_retry(root,plan,state,repository_parent(root))
                if any(file_sha256(resolve_relative(root,rel))!=h for rel,h in commit_paths.items()):_refuse('A scoped checkpoint byte changed immediately before commit')
                result=create_checkpoint_commit(root,plan['current_parent'],commit_paths,run_id,repair_id,'review_queue_checkpoint_completion','pass')
                if fail_after=='content_commit':raise InjectedCrash('after own content commit before journal')
                if result.get('status')!='committed':_refuse('No scoped completion commit was created')
                state['content_commit']=result['resulting_commit'];_save(path,state)
        content=state['content_commit']
        _check_retry(root,plan,state,repository_parent(root))
        if not _verify_commit(root,content,plan['current_parent'],commit_paths,run_id,repair_id,'review_queue_checkpoint_completion',plan['git_identity']):_refuse('Content commit proof changed')
        if cp['phase']=='backup_recorded':cp=record_git_commit(root,run_id,content)
        repair_path=receipt_path(root,repair_id);operation={'type':'review_queue_checkpoint_completion','of_receipt':plan['receipt_id'],'original_receipt_sha256':plan['original_receipt_sha256'],'plan_id':plan_id,'historical_parent':None,'prospective_parent':plan['current_parent'],'original_proposal_id':_receipt(receipt_path(root,plan['receipt_id']))['proposal_id'],'case_revision':plan['case_revision'],'case_etag':plan['case_etag'],'repair_identity':plan['repair_identity'],'intent_ref':intent['path'],'intent_sha256':intent['sha256']}
        if not repair_path.exists():
            if any(file_sha256(resolve_relative(root,rel))!=h for rel,h in commit_paths.items()):_refuse('A scoped checkpoint byte changed after commit')
            receipt=recorder.finalize('pass',['TRANSACTION_RECOVERED'],affected_paths=[intent['path']],case_id=plan['case_id'],terminal_state='held',transaction={**cp,'phase':'finalized'},git={'status':'committed','expected_parent':plan['current_parent'],'resulting_commit':content,'paths':sorted(commit_paths)},operation=operation)
        else:
            receipt=_receipt(repair_path)
            if (receipt.get('run_id')!=run_id or receipt.get('receipt_id')!=repair_id or receipt.get('operation')!=operation
                    or receipt.get('verdict')!='pass' or receipt.get('proposal_id') is not None
                    or (receipt.get('git') or {}).get('resulting_commit')!=content):_refuse('Repair receipt proof changed')
        if fail_after=='receipt':raise InjectedCrash('after durable repair receipt')
        index_rel=receipt_index_path(root).relative_to(root).as_posix();old_index=_blob(root,_entry(root,content,index_rel));expected_index=old_index+(canonical_json(_row(receipt))+'\n').encode()
        terminal_hashes={repair_path.relative_to(root).as_posix():file_sha256(repair_path),index_rel:content_sha256(expected_index)}
        head=repository_parent(root)
        if head!=content:
            if not _verify_commit(root,head,content,terminal_hashes,run_id,repair_id,'receipt',plan['git_identity']):_refuse('Terminal commit or HEAD changed')
            state['terminal_commit']=head;_save(path,state)
        _check_retry(root,plan,state,head)
        if head==content:
            current=receipt_index_path(root).read_bytes()
            if current not in (old_index,expected_index):_refuse('Receipt index gained unproved rows')
            if current==old_index:index_receipt(root,receipt,project_member_surfaces=False,checkpoint_git=False)
            with file_lock(root,'apply'),file_lock(root,'receipt-index'):
                _check_retry(root,plan,state,repository_parent(root))
                if receipt_index_path(root).read_bytes()!=expected_index or file_sha256(repair_path)!=terminal_hashes[repair_path.relative_to(root).as_posix()]:_refuse('Terminal receipt/index bytes changed before checkpoint')
                create_receipt_checkpoint(root,receipt,terminal_hashes)
                if fail_after=='terminal_commit':raise InjectedCrash('after terminal commit before journal')
                head=repository_parent(root)
                if not _verify_commit(root,head,content,terminal_hashes,run_id,repair_id,'receipt',plan['git_identity']):_refuse('Terminal receipt commit was not verified')
                state['terminal_commit']=head;_save(path,state)
        # A crash may precede reconciliation of selected user-index entries.
        with file_lock(root,'apply'):
            _check_retry(root,plan,state,head)
            _reconcile_user_index(root,head,[*commit_paths,repair_path.relative_to(root).as_posix()])
        cp=finalize_transaction(root,run_id);state['phase']='finalized';_save(path,state)
        return {'ok':True,'receipt':receipt,'checkpoint':cp,'git_commit':content,'receipt_commit':head,'case_unchanged':True,'wiki_admitted':False,'original_receipt_unchanged':True}
