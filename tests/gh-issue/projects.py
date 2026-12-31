#!/usr/bin/env python3
"""Exercise public gh-issue commands with synthetic GitHub and Git state."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import shutil
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / 'skills/engineering/gh-issue/scripts'


class Projects(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='gh-issue-project-tests-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / 'config.json'
        self.config.write_text('{}')
        self.fixture = self.root / 'github.json'
        self.calls = self.root / 'calls.jsonl'
        self.fixture.write_text(json.dumps(self.github_issue()))
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        gh = bin_dir / 'gh'
        gh.write_text('#!' + __import__('sys').executable + '\n' + r"""
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
p = Path(os.environ['FAKE_GITHUB'])
data = json.loads(p.read_text())
if args[:2] == ['api', 'graphql']:
    query = next(a[6:] for a in args if a.startswith('query='))
    if query.startswith('@'):
        query = Path(query[1:]).read_text()
    if 'setIssueStatus(' in query:
        with open(os.environ['FAKE_CALLS'], 'a') as f: f.write(json.dumps(args) + '\n')
        if os.environ.get('FAIL_NATIVE'):
            print(json.dumps({'errors':[{'message':'write denied'}]}))
            sys.exit(0)
        variables = dict(a.split('=',1) for a in args if '=' in a)
        issue = data['data']['repository']['issue']
        while issue['id'] != variables['issueId']:
            issue = issue['parent']
        option = next(o for o in issue['repository']['planningStatuses']['nodes']
                      if o['id'] == variables['statusId'])
        issue['status'] = option
        p.write_text(json.dumps(data))
        print(json.dumps({'data':{'setIssueStatus':{'issue':issue}}}))
    elif 'planningStatuses(' in query and os.environ.get('DENY_READ'):
        sys.stderr.write('access denied')
        sys.exit(1)
    elif 'planningStatuses(' in query and os.environ.get('NO_NATIVE'):
        sys.stderr.write('gh: unsupported field')
        print(json.dumps({'errors':[{'extensions':{'code':'undefinedField','fieldName':'planningStatuses',
            'typeName':'Repository'}, 'message':'unsupported field'}]}))
        sys.exit(1)
    else:
        print(json.dumps(data))
elif args[:2] == ['pr', 'list']:
    print(os.environ.get('FAKE_PRS', '[]'))
elif args[:2] == ['issue', 'close']:
    with open(os.environ['FAKE_CALLS'], 'a') as f: f.write(json.dumps(args) + '\n')
    data['data']['repository']['issue'].update(state='CLOSED', stateReason='COMPLETED')
    p.write_text(json.dumps(data))
elif args[:2] == ['issue', 'develop']:
    with open(os.environ['FAKE_CALLS'], 'a') as f: f.write(json.dumps(args) + '\n')
    if os.environ.get('FAIL_DEVELOP'):
        sys.stderr.write('simulated branch creation failure')
        sys.exit(1)
    import subprocess
    branch = args[args.index('--name') + 1]
    base = args[args.index('--base') + 1]
    git = os.environ['REAL_GIT']
    remote = os.environ['FAKE_REMOTE']
    oid = subprocess.check_output([git, '--git-dir='+remote, 'rev-parse', 'refs/heads/'+base], text=True).strip()
    subprocess.run([git,'--git-dir='+remote,'update-ref','refs/heads/'+branch,oid],check=True)
    data['data']['repository']['issue']['linkedBranches'] = {'totalCount':1,'nodes':[
        {'ref':{'name':branch,'repository':{'nameWithOwner':'org/repo'}}}]}
    p.write_text(json.dumps(data))
elif args[:2] == ['project', 'item-edit']:
    with open(os.environ['FAKE_CALLS'], 'a') as f: f.write(json.dumps(args) + '\n')
    item_id = args[args.index('--id') + 1]
    if os.environ.get('FAIL_ITEM') == item_id:
        sys.stderr.write('simulated write failure')
        sys.exit(1)
    field_id = args[args.index('--field-id') + 1]
    option_id = args[args.index('--single-select-option-id') + 1]
    issue = data['data']['repository']['issue']
    while issue:
        for item in issue['projectItems']['nodes']:
            if item['id'] != item_id: continue
            field = next(f for f in item['project']['fields']['nodes'] if f['id'] == field_id)
            option = next(o for o in field['options'] if o['id'] == option_id)
            values = [v for v in item['fieldValues']['nodes'] if v['field']['id'] != field_id]
            values.append({'field': {'id':field_id,'name':field['name']}, 'optionId':option_id,'name':option['name']})
            item['fieldValues'] = {'totalCount':len(values),'nodes':values}
        issue = issue.get('parent')
    p.write_text(json.dumps(data))
else:
    sys.stderr.write('unexpected gh call: ' + repr(args))
    sys.exit(70)
""")
        gh.chmod(0o755)
        self.env = {**os.environ, 'AGENT_SKILLS_CONFIG': str(self.config),
                    'PATH': str(bin_dir) + os.pathsep + os.environ['PATH'],
                    'FAKE_GITHUB':str(self.fixture), 'FAKE_CALLS':str(self.calls)}

    @staticmethod
    def github_issue():
        items = []
        for number, name in [(4, 'Status'), (5, 'Delivery stage')]:
            field_id = 'field-' + str(number)
            items.append({'id':'item-' + str(number), 'project': {
                'id':'project-' + str(number), 'number':number, 'title':'Board ' + str(number),
                'owner':{'login':'ORG'}, 'fields':{'totalCount':1,'nodes':[
                    {'id':field_id,'name':name,'options':[
                        {'id':'todo','name':'Todo'}, {'id':'active','name':'In progress'}, {'id':'done','name':'Done'}]}
                ]}}, 'fieldValues':{'totalCount':1,'nodes':[
                    {'field':{'id':field_id,'name':name},'optionId':'todo','name':'Todo'}]}})
        return {'data':{'repository':{'nameWithOwner':'org/repo','defaultBranchRef':{'name':'main'},'issue':{
            'number':1,'title':'Test issue','state':'OPEN','stateReason':None,
            'url':'https://github.com/org/repo/issues/1','repository':{'nameWithOwner':'org/repo'},
            'projectItems':{'totalCount':len(items),'nodes':items},'parent':None,
            'subIssues':{'totalCount':0,'nodes':[]},'labels':{'nodes':[]},
            'blockedBy':{'totalCount':0,'nodes':[]},'linkedBranches':{'totalCount':0,'nodes':[]},
            'assignees':{'totalCount':1,'nodes':[{'login':'tester'}]}}}}}

    def mapping(self):
        return {'projectSync': {'boards': {
            'org/4': {'fields': {'STATUS': {'start': 'IN PROGRESS', 'complete': 'done'}}},
            'org/5': {'enabled': False}
        }}}


    def run_command(self, command, *args, code=0, decode=True):
        result = subprocess.run([str(SCRIPTS / command), *args], env=self.env,
                                capture_output=True, text=True, cwd=self.root)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout) if decode else result.stdout

    def git(self, *args):
        return subprocess.check_output([self.env['REAL_GIT'], '-C', str(self.root), *args], text=True).strip()

    def setup_repository(self):
        self.env['REAL_GIT'] = shutil.which('git')
        remote = self.root / 'remote.git'
        self.env['FAKE_REMOTE'] = str(remote)
        subprocess.run([self.env['REAL_GIT'],'init','-q','--bare',str(remote)],check=True)
        self.git('init','-q','-b','main')
        self.git('config','user.name','Test')
        self.git('config','user.email','test@example.com')
        self.git('config','url.' + str(remote) + '.insteadOf','https://github.com/org/repo.git')
        self.git('remote','add','origin','https://github.com/org/repo.git')
        (self.root / 'base.txt').write_text('base\n')
        self.git('add','base.txt')
        self.git('commit','-qm','Initial')
        self.git('push','-qu','origin','main')
        git_wrapper = self.root / 'bin/git'
        git_wrapper.write_text('#!/bin/sh\nif [ "$1" = remote ] && [ "$2" = get-url ]; then\n  exec "$REAL_GIT" config --get remote.origin.url\nfi\nexec "$REAL_GIT" "$@"\n')
        git_wrapper.chmod(0o755)
        mapping = self.mapping()
        mapping.update(worktreeRoot=str(self.root / 'worktrees'))
        self.config.write_text(json.dumps(mapping))

    def native_fixture(self, boards=True):
        data = self.github_issue()
        issue = data['data']['repository']['issue']
        def option(key, name, status_id):
            done = key == 'completed'
            return {'id': status_id, 'name': name, 'category': {'key': key,
                    'state': 'CLOSED' if done else 'OPEN', 'stateReason': 'COMPLETED' if done else None}}
        options = [option('planned', 'Todo', 'todo-native'), option('started', 'In progress', 'started-native'),
                   option('started', 'In review', 'review-native'), option('completed', 'Done', 'done-native')]
        issue['repository']['planningStatuses'] = {'totalCount':len(options),'nodes':options}
        issue.update(id='issue-1', viewerCanSetStatus=True, status=options[0])
        if not boards:
            issue['projectItems'] = {'totalCount':0, 'nodes':[]}
        self.fixture.write_text(json.dumps(data))
        return data, issue

    def test_native_without_board_after_workspace_and_idempotent_resume(self):
        self.setup_repository()
        self.native_fixture(boards=False)
        self.env['FAIL_DEVELOP'] = 'true'
        self.run_command('start.sh', 'start', 'org/repo', '1', code=1, decode=False)
        self.assertNotIn('statusId=', self.calls.read_text())
        del self.env['FAIL_DEVELOP']
        output = self.run_command('start.sh', 'start', 'org/repo', '1', decode=False)
        self.assertIn('In progress [updated]', output)
        self.assertIn('no assigned boards', output)
        before = self.calls.read_bytes()
        self.assertIn('In progress [unchanged]', self.run_command(
            'start.sh','resume','org/repo','1',decode=False))
        self.assertIn('Issue status: In progress', self.run_command(
            'status.sh','org/repo','1',decode=False))
        self.assertEqual(self.calls.read_bytes(), before)

    def test_independent_targets_and_partial_retry(self):
        data, issue = self.native_fixture()
        issue['projectItems']['nodes'][0]['project']['fields']['nodes'][0]['options'][1]['name'] = 'Building'
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/4']['fields']['STATUS']['start'] = 'Building'
        self.config.write_text(json.dumps(mapping))
        self.fixture.write_text(json.dumps(data))
        for event in ['start','status']:
            plan = self.run_command('project-transition.sh',event,'org/repo','1','--dry-run')
            self.assertEqual(plan['nativeStatuses'][0]['expected'], 'In progress')
            self.assertEqual(plan['updates'][0]['expected'], 'Building')
        self.assertFalse(self.calls.exists())
        self.env['FAIL_ITEM'] = 'item-4'
        result = self.run_command('project-start.sh','org/repo','1',code=2)
        self.assertEqual(result['nativeStatuses'][0]['status'], 'updated')
        self.assertEqual(result['updates'][0]['status'], 'failed')
        del self.env['FAIL_ITEM']
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual(result['nativeStatuses'][0]['status'], 'unchanged')
        self.assertEqual(result['updates'][0]['status'], 'updated')
        self.assertEqual(self.calls.read_text().count('statusId=started-native'),1)

    def test_permission_and_native_mutation_errors(self):
        self.config.write_text(json.dumps(self.mapping()))
        data, issue = self.native_fixture()
        issue['viewerCanSetStatus'] = False
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-start.sh','org/repo','1',code=2)
        self.assertIn('permission', result['nativeStatuses'][0]['error'])
        self.assertFalse(self.calls.exists())
        self.native_fixture()
        self.env['FAIL_NATIVE'] = '1'
        result = self.run_command('project-start.sh','org/repo','1',code=2)
        self.assertEqual(result['nativeStatuses'][0]['status'],'failed')
        self.assertEqual(result['updates'][0]['status'],'pending')
        self.assertNotIn('item-edit', self.calls.read_text())

    def test_native_completion_only_after_close_and_review_preserved(self):
        self.config.write_text(json.dumps(self.mapping()))
        data, issue = self.native_fixture(boards=False)
        issue['status'] = issue['repository']['planningStatuses']['nodes'][2]
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual(result['nativeStatuses'][0]['current'], 'In review')
        self.run_command('project-transition.sh','complete','org/repo','1','--preflight')
        self.run_command('project-transition.sh','complete','org/repo','1',code=2)
        self.assertFalse(self.calls.exists())
        issue.update(state='CLOSED',stateReason='COMPLETED')
        self.fixture.write_text(json.dumps(data))
        self.run_command('project-transition.sh','complete','org/repo','1')
        self.assertIn('statusId=done-native', self.calls.read_text())

    def test_older_schema_reports_unavailable_and_still_updates_board(self):
        self.config.write_text(json.dumps(self.mapping()))
        self.env['NO_NATIVE'] = '1'
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual(result['nativeStatuses'][0]['status'],'unavailable')
        self.assertEqual(result['updates'][0]['status'],'updated')

    def test_native_read_failure_never_falls_back_to_board_only(self):
        self.config.write_text(json.dumps(self.mapping()))
        self.env['DENY_READ'] = '1'
        result = self.run_command('project-start.sh','org/repo','1',code=2)
        self.assertIn('access denied',result['message'])
        self.assertFalse(self.calls.exists())

    def test_native_repository_choices_and_missing_status(self):
        data, issue = self.native_fixture(boards=False)
        issue['status'] = None
        options = issue['repository']['planningStatuses']
        options['nodes'][1]['name'] = 'Building'
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-start.sh','org/repo','1',code=2)
        self.assertEqual(result['nativeStatuses'][0]['status'],'blocked')
        self.assertFalse(self.calls.exists())
        options['nodes'].pop(2)
        options['totalCount'] = len(options['nodes'])
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual(result['nativeStatuses'][0]['expected'],'Building')
        self.assertEqual(result['nativeStatuses'][0]['status'],'updated')

    def test_incomplete_native_options_do_not_change_status(self):
        self.config.write_text(json.dumps(self.mapping()))
        data, issue = self.native_fixture()
        options = issue['repository']['planningStatuses']['nodes']
        for invalid in (None, {'id': 'missing-category', 'name': 'In progress'}):
            options[1] = invalid
            self.fixture.write_text(json.dumps(data))
            result = self.run_command('project-start.sh','org/repo','1',code=2)
            self.assertEqual(result['status'], 'blocked')
            self.assertFalse(self.calls.exists())

    def test_missing_native_target_does_not_block_an_independent_board(self):
        self.config.write_text(json.dumps(self.mapping()))
        data, issue = self.native_fixture()
        choices = issue['repository']['planningStatuses']
        choices['nodes'] = [item for item in choices['nodes'] if item['category']['key'] != 'started']
        choices['totalCount'] = len(choices['nodes'])
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual(result['nativeStatuses'][0]['status'],'unavailable')
        self.assertEqual(result['updates'][0]['status'],'updated')
        self.assertNotIn('statusId=', self.calls.read_text())

    def test_closed_status_is_readable_without_completion(self):
        data, issue = self.native_fixture(boards=False)
        issue.update(state='CLOSED', stateReason='NOT_PLANNED',
                     status={'id':'declined','name':'Not planned','category':{
                         'key':'not_planned','state':'CLOSED','stateReason':'NOT_PLANNED'}})
        self.fixture.write_text(json.dumps(data))
        output = self.run_command('status.sh','org/repo','1',decode=False)
        self.assertIn('Issue status: Not planned', output)
        self.assertIn('Next: none', output)
        self.assertFalse(self.calls.exists())

    def test_native_completion_selects_done_and_skips_matching_id(self):
        data, issue = self.native_fixture(boards=False)
        options = issue['repository']['planningStatuses']
        released = dict(options['nodes'][-1], id='released', name='Released')
        options['nodes'].append(released)
        options['totalCount'] += 1
        issue.update(state='CLOSED',stateReason='COMPLETED',status=released)
        self.fixture.write_text(json.dumps(data))
        output = self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertIn('done-native',output)
        before = self.calls.read_bytes()
        self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertEqual(self.calls.read_bytes(),before)

    def test_missing_board_mapping_keeps_native_progress(self):
        data, issue = self.native_fixture()
        issue['status'] = issue['repository']['planningStatuses']['nodes'][2]
        self.fixture.write_text(json.dumps(data))
        output = self.run_command('status.sh','org/repo','1',decode=False)
        self.assertIn('Issue status: In review', output)
        self.assertIn('Project status: needs attention', output)
        self.assertIn('Started: yes', output)
        self.assertIn('Next: continue or finish issue #1', output)
        invalid = self.mapping()
        invalid['projectSync']['boards']['org/4']['fields']['STATUS']['start'] = 'No such option'
        self.config.write_text(json.dumps(invalid))
        output = self.run_command('status.sh','org/repo','1',decode=False)
        self.assertIn('Issue status: In review', output)
        self.assertIn('Project status: needs attention', output)
        self.assertFalse(self.calls.exists())

    def test_parent_board_does_not_hide_boardless_child(self):
        self.setup_repository()
        data, issue = self.native_fixture()
        parent = json.loads(json.dumps(issue))
        parent.update(id='issue-2', number=2, url='https://github.com/org/repo/issues/2')
        issue.update(projectItems={'totalCount':0,'nodes':[]}, parent=parent)
        self.fixture.write_text(json.dumps(data))
        output = self.run_command('start.sh','start','org/repo','1',decode=False)
        self.assertIn('org/repo#1: no assigned boards', output)
        self.assertIn('Project org/4 issue #2: Status', output)

    def test_native_uses_ancestor_repository_and_honors_ancestor_setting(self):
        data, issue = self.native_fixture(boards=False)
        parent = json.loads(json.dumps(issue))
        parent.update(id='issue-2', number=2, url='https://github.com/other/repo/issues/2')
        parent['repository']['nameWithOwner'] = 'other/repo'
        parent['repository']['planningStatuses']['nodes'][1]['id'] = 'other-start'
        issue['parent'] = parent
        self.fixture.write_text(json.dumps(data))
        self.config.write_text('{"projectSync":{"ancestors":false}}')
        result = self.run_command('project-start.sh','org/repo','1','--dry-run')
        self.assertEqual([r['issue'] for r in result['nativeStatuses']],[1])
        self.config.write_text('{}')
        result = self.run_command('project-start.sh','org/repo','1')
        self.assertEqual([r['statusId'] for r in result['nativeStatuses']],['started-native','other-start'])
        self.assertEqual(self.calls.read_text().count('statusId=other-start'),1)

    def test_public_start_resume_and_status_share_assigned_board_resolution(self):
        self.setup_repository()
        output = self.run_command('start.sh','start','org/repo','1',decode=False)
        self.assertIn('Status: started', output)
        worktree = Path(next(line.split(': ',1)[1] for line in output.splitlines() if line.startswith('Worktree: ')))
        self.assertEqual(subprocess.check_output([self.env['REAL_GIT'],'-C',str(worktree),'branch','--show-current'],text=True).strip(), 'feat/issue-1-test-issue')
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual([call[:2] for call in calls], [['issue','develop'],['project','item-edit']])
        output = self.run_command('start.sh','resume','org/repo','1',decode=False)
        self.assertIn('Status: existing_worktree', output)
        before = self.calls.read_text()
        output = self.run_command('status.sh','org/repo','1',decode=False)
        self.assertIn('org/4: Status=In progress', output)
        self.assertEqual(self.calls.read_text(), before)

    def test_public_start_does_not_update_boards_on_workspace_failure_and_can_retry(self):
        self.setup_repository()
        self.env['FAIL_DEVELOP'] = 'true'
        output = self.run_command('start.sh','start','org/repo','1',code=1,decode=False)
        self.assertNotIn('item-edit', self.calls.read_text())
        del self.env['FAIL_DEVELOP']
        self.run_command('start.sh','start','org/repo','1',decode=False)
        self.assertIn('item-edit', self.calls.read_text())

    def test_public_finish_reconciles_no_change_completion_and_closed_issue(self):
        self.setup_repository()
        self.run_command('start.sh','start','org/repo','1',decode=False)
        output = self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertIn('closed as completed', output)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(calls[-2][:2], ['issue','close'])
        self.assertEqual(calls[-1][-1], 'done')
        # A subsequent finish repairs an external drift on the already completed issue.
        data = json.loads(self.fixture.read_text())
        value = data['data']['repository']['issue']['projectItems']['nodes'][0]['fieldValues']['nodes'][0]
        value.update(optionId='todo', name='Todo')
        self.fixture.write_text(json.dumps(data))
        self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertEqual(json.loads(self.calls.read_text().splitlines()[-1])[-1], 'done')

    def test_public_finish_pr_readiness_and_closed_unmerged_pr_never_mark_done(self):
        self.setup_repository()
        self.native_fixture()
        output = self.run_command('start.sh','start','org/repo','1',decode=False)
        worktree = Path(next(line.split(': ',1)[1] for line in output.splitlines() if line.startswith('Worktree: ')))
        (worktree / 'change.txt').write_text('change')
        before = self.calls.read_text()
        output = self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertIn('require review and validation', output)
        self.assertEqual(self.calls.read_text(), before)
        self.env['FAKE_PRS'] = '[{"state":"CLOSED","url":"https://example.invalid/pr","baseRefName":"main"}]'
        self.run_command('finish.sh','org/repo','1',code=2,decode=False)
        self.assertEqual(self.calls.read_text(), before)

    def test_tiers_merge_fields_disable_and_report_provenance(self):
        self.config.write_text(json.dumps({
            'schemaVersion': 2,
            'projectSync': {'boards': {'org/4': {'fields': {'Status': {'start': 'Active', 'complete': 'Done'}}}}},
            'organizations': {'ORG': {'projectSync': {'boards': {'Org/4': {'fields': {'status': {'start': 'Doing'}}}}}}},
            'repositories': {'Org/Repo': {'projectSync': {'boards': {'org/4': {'enabled': False}}}}}
        }))
        result = self.run_command('config.sh', 'org/repo')
        board = result['effective']['projectSync']['boards']['org/4']
        self.assertFalse(board['enabled'])
        self.assertEqual(board['fields']['status'], {'start': 'Doing', 'complete': 'Done'})
        self.assertEqual(result['sources']['projectSync.boards.org/4.fields.status.start'], 'organization:org')
        before = self.config.read_bytes()
        result = self.run_command('config.sh', 'ORG/REPO', '--override',
                                  '{"projectSync":{"boards":{"org/4":{"enabled":true}}}}')
        self.assertTrue(result['effective']['projectSync']['boards']['org/4']['enabled'])
        self.assertEqual(self.config.read_bytes(), before)

    def test_config_discovers_only_assigned_boards_and_saves_confirmed_preview(self):
        result = self.run_command('config.sh', 'org/repo', '--issue', '1', code=2)
        self.assertEqual(result['status'], 'needs_input')
        self.assertEqual([b['identity'] for b in result['boards']], ['org/4', 'org/5'])
        before = self.config.read_bytes()
        args = ['org/repo', '--issue', '1', '--scope', 'organization', '--set', json.dumps(self.mapping())]
        preview = self.run_command('config.sh', *args)
        self.assertEqual(preview['status'], 'preview')
        self.assertEqual(self.config.read_bytes(), before)
        saved = self.run_command('config.sh', *args, '--confirm', preview['token'])
        self.assertEqual(saved['status'], 'saved')
        self.assertIn('org', json.loads(self.config.read_text())['organizations'])
        self.assertFalse(self.calls.exists())
        result = self.run_command('config.sh', 'org/repo', '--issue', '1')
        self.assertEqual(result['status'], 'configured')

    def test_config_rejects_stale_preview_and_unassigned_board_selection(self):
        args = ['org/repo', '--issue', '1', '--set', json.dumps(self.mapping())]
        preview = self.run_command('config.sh', *args)
        self.config.write_text('{"worktreeManager":"git"}')
        result = self.run_command('config.sh', *args, '--confirm', preview['token'], code=2)
        self.assertEqual(result['status'], 'stale_preview')
        self.assertEqual(json.loads(self.config.read_text()), {'worktreeManager':'git'})
        result = self.run_command('config.sh', 'org/repo', '--issue', '1', '--set',
                                  '{"projectSync":{"boards":{"org/99":{"enabled":false}}}}', code=2)
        self.assertIn('not assigned', result['message'])

    def test_start_updates_only_assigned_managed_fields_with_canonical_ids(self):
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/99'] = {'fields': {'Status': {'start':'Invalid'}}}
        self.config.write_text(json.dumps(mapping))
        preview = self.run_command('project-transition.sh', 'start', 'org/repo', '1', '--dry-run')
        self.assertFalse(self.calls.exists())
        self.assertEqual(len(preview['updates']), 1)
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual(result['updates'][0]['status'], 'updated')
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(calls, [['project','item-edit','--id','item-4','--project-id','project-4',
                                  '--field-id','field-4','--single-select-option-id','active']])
        again = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual(again['updates'][0]['status'], 'unchanged')
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_completion_requires_completed_issue_and_status_is_read_only(self):
        self.config.write_text(json.dumps(self.mapping()))
        result = self.run_command('project-transition.sh', 'complete', 'org/repo', '1', code=2)
        self.assertIn('completion', result['message'])
        data = self.github_issue()
        issue = data['data']['repository']['issue']
        issue.update(state='CLOSED', stateReason='NOT_PLANNED')
        self.fixture.write_text(json.dumps(data))
        self.run_command('project-transition.sh', 'complete', 'org/repo', '1', code=2)
        self.assertFalse(self.calls.exists())
        issue['stateReason'] = 'COMPLETED'
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-transition.sh', 'status', 'org/repo', '1')
        self.assertEqual(result['updates'][0]['expected'], 'Done')
        self.assertFalse(self.calls.exists())
        result = self.run_command('project-transition.sh', 'complete', 'org/repo', '1')
        self.assertEqual(result['updates'][0]['expected'], 'Done')
        self.assertEqual(result['updates'][0]['status'], 'updated')

    def test_all_boards_validate_before_writes_and_partial_failures_are_retryable(self):
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/5'] = {'fields':{'Delivery stage':{'start':'missing','complete':'Done'}}}
        self.config.write_text(json.dumps(mapping))
        self.run_command('project-transition.sh', 'start', 'org/repo', '1', code=2)
        self.assertFalse(self.calls.exists())
        mapping['projectSync']['boards']['org/5']['fields']['Delivery stage']['start'] = 'In progress'
        self.config.write_text(json.dumps(mapping))
        self.env['FAIL_ITEM'] = 'item-5'
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1', code=2)
        self.assertEqual([u['status'] for u in result['updates']], ['updated','failed'])
        del self.env['FAIL_ITEM']
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual([u['status'] for u in result['updates']], ['unchanged','updated'])

    def test_unknown_assigned_board_returns_setup_before_any_write(self):
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1', code=2)
        self.assertEqual(result['status'], 'needs_input')
        self.assertEqual(len(result['unresolved']), 2)
        self.assertFalse(self.calls.exists())


    def test_retired_manager_settings_are_ignored_at_every_tier(self):
        for tier in ('global', 'organization', 'repository', 'invocation'):
            with self.subTest(tier=tier):
                setting = {'worktreeManager': 'legacy-manager'}
                config = {'global': setting,
                          'organization': {'organizations': {'org': setting}},
                          'repository': {'repositories': {'org/repo': setting}},
                          'invocation': {}}[tier]
                self.config.write_text(json.dumps(config))
                args = ['org/repo']
                if tier == 'invocation':
                    args += ['--override', json.dumps(setting)]
                result = self.run_command('config.sh', *args)
                self.assertNotIn('worktreeManager', result['effective'])
                self.assertNotIn('worktreeManager', result['sources'])

    def test_legacy_migration_preserves_owner_scope_and_unrelated_settings(self):
        original = {'worktreeManager':'git','customSetting':{'retain':True},
                    'projectStatus':{'enabled':True,'owner':'ORG','number':4,'field':'Status','startOption':'In Progress'},
                    'repositories':{'org/repo':{'taskBranchTemplate':'feat/task-{number}-{slug}'}}}
        self.config.write_text(json.dumps(original))
        result = self.run_command('config.sh','other/repo')
        self.assertEqual(result['effective']['projectSync']['boards'], {})
        result = self.run_command('config.sh','org/repo')
        self.assertEqual(result['effective']['projectSync']['boards']['org/4']['fields']['status'], {'start':'In Progress'})
        args = ['org/repo','--issue','1','--set',json.dumps(self.mapping())]
        preview = self.run_command('config.sh',*args)
        self.assertEqual(json.loads(self.config.read_text()), original)
        self.run_command('config.sh',*args,'--confirm',preview['token'])
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved['customSetting'], {'retain':True})
        self.assertEqual(saved['repositories']['org/repo']['taskBranchTemplate'],'feat/task-{number}-{slug}')
        self.assertNotIn('worktreeManager', saved)
        self.assertNotIn('projectStatus', saved)
        self.assertEqual(saved['schemaVersion'], 2)
        self.assertEqual(self.run_command('config.sh','other/repo')['effective']['projectSync']['boards'], {})

    def test_legacy_unnamed_rule_requires_explicit_assigned_board_choices(self):
        self.config.write_text(json.dumps({'repositories':{'org/repo':{
            'projectStatus':{'enabled':True,'field':'Status','startOption':'In Progress'}}}}))
        result = self.run_command('project-transition.sh','start','org/repo','1',code=2)
        self.assertEqual(result['status'],'needs_input')
        self.assertFalse(self.calls.exists())

    def test_case_collisions_and_incomplete_discovery_block_before_writes(self):
        self.config.write_text(json.dumps(self.mapping()))
        data = self.github_issue()
        fields = data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['fields']
        fields['nodes'].append(dict(fields['nodes'][0],id='other-field',name='STATUS'))
        fields['totalCount'] = 2
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-transition.sh','start','org/repo','1',code=2)
        self.assertEqual(result['status'],'needs_input')
        self.assertEqual(len(result['candidates']),2)
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/4']['fields'] = {'id:field-4':{'start':'In progress','complete':'Done'}}
        self.config.write_text(json.dumps(mapping))
        self.run_command('project-transition.sh','start','org/repo','1','--dry-run')
        data['data']['repository']['issue']['projectItems']['totalCount'] = 3
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-transition.sh','start','org/repo','1',code=2)
        self.assertIn('Incomplete', result['message'])
        self.assertFalse(self.calls.exists())

    def test_no_boards_disabled_sync_and_unmanaged_boards_do_not_write(self):
        data = self.github_issue()
        data['data']['repository']['issue']['projectItems'] = {'totalCount':0,'nodes':[]}
        self.fixture.write_text(json.dumps(data))
        self.assertEqual(self.run_command('project-transition.sh','start','org/repo','1')['updates'], [])
        self.fixture.write_text('invalid json')
        self.config.write_text('{"projectSync":{"enabled":false}}')
        self.assertEqual(self.run_command('project-transition.sh','start','org/repo','1')['status'], 'disabled')
        self.fixture.write_text(json.dumps(self.github_issue()))
        self.config.write_text('{"projectSync":{"boards":{"org/4":{"enabled":false},"org/5":{"enabled":false}}}}')
        self.assertEqual(self.run_command('project-transition.sh','start','org/repo','1')['updates'], [])
        self.assertFalse(self.calls.exists())

    def test_parent_uses_own_repository_settings_and_completion_stays_focused(self):
        data = self.github_issue()
        parent = self.github_issue()['data']['repository']['issue']
        parent.update(number=2,url='https://github.com/another/repo/issues/2',repository={'nameWithOwner':'another/repo'})
        for item in parent['projectItems']['nodes']:
            item['id'] = 'parent-' + item['id']
        data['data']['repository']['issue']['parent'] = parent
        self.fixture.write_text(json.dumps(data))
        mapping = self.mapping()
        mapping['repositories'] = {'another/repo':{'projectSync':{'boards':{'org/4':{'fields':{'Status':{'start':'Done'}}}}}}}
        self.config.write_text(json.dumps(mapping))
        result = self.run_command('project-transition.sh','start','org/repo','1','--dry-run')
        self.assertEqual([(u['repository'],u['expected']) for u in result['updates']], [('org/repo','In progress'),('another/repo','Done')])
        mapping['projectSync']['ancestors'] = False
        self.config.write_text(json.dumps(mapping))
        self.assertEqual(len(self.run_command('project-transition.sh','start','org/repo','1','--dry-run')['updates']),1)
        data['data']['repository']['issue'].update(state='CLOSED',stateReason='COMPLETED')
        self.fixture.write_text(json.dumps(data))
        self.assertEqual(len(self.run_command('project-transition.sh','complete','org/repo','1','--dry-run')['updates']),1)

    def test_default_provenance_and_invalid_legacy_configuration(self):
        result = self.run_command('config.sh','org/repo')
        self.assertEqual(result['sources']['projectSync.enabled'], 'default')
        for invalid in [{'projectStatus':'wrong'}, {'organizations':{'ORG':{},'org':{}}},
                        {'schemaVersion':99}, {'projectSync':{'boards':{'org/4':{'fields':{'Status':{'start':3}}}}}}]:
            self.config.write_text(json.dumps(invalid))
            self.assertEqual(self.run_command('config.sh','org/repo',code=2)['status'],'blocked')


    def test_legacy_repository_target_replaces_shared_target_without_extra_writes(self):
        self.config.write_text(json.dumps({
            'projectStatus':{'enabled':True,'owner':'org','number':4,'startOption':'In progress'},
            'repositories':{'org/repo':{'projectStatus':{'owner':'org','number':5,'field':'Delivery stage'}}}
        }))
        result = self.run_command('project-transition.sh','start','org/repo','1','--dry-run')
        self.assertEqual([u['board'] for u in result['updates']], ['org/5'])

    def test_public_start_setup_precedes_branch_mutation_and_override_is_ephemeral(self):
        self.setup_repository()
        mapping = json.loads(self.config.read_text())
        mapping['projectSync']['boards'] = {}
        self.config.write_text(json.dumps(mapping))
        result = self.run_command('start.sh','start','org/repo','1',code=2)
        self.assertEqual(result['status'],'needs_input')
        self.assertFalse(self.calls.exists())
        before = self.config.read_bytes()
        self.run_command('start.sh','start','--project-override',json.dumps(self.mapping()),'org/repo','1',decode=False)
        self.assertEqual(self.config.read_bytes(),before)

    def test_multiple_fields_same_board_and_option_ambiguity(self):
        data = self.github_issue()
        board = data['data']['repository']['issue']['projectItems']['nodes'][0]
        fields = board['project']['fields']
        fields['nodes'].append({'id':'phase','name':'Phase','options':[{'id':'build','name':'Build'},{'id':'ship','name':'Ship'}]})
        fields['totalCount'] = 2
        self.fixture.write_text(json.dumps(data))
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/4']['fields']['Phase'] = {'start':'Build','complete':'Ship'}
        self.config.write_text(json.dumps(mapping))
        result = self.run_command('project-transition.sh','start','org/repo','1','--dry-run')
        self.assertEqual([u['fieldId'] for u in result['updates']],['field-4','phase'])
        fields['nodes'][0]['options'].append({'id':'ambiguous','name':'IN PROGRESS'})
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-transition.sh','start','org/repo','1',code=2)
        self.assertEqual(result['status'],'needs_input')
        self.assertFalse(self.calls.exists())

    def test_config_can_disambiguate_an_inherited_field_without_adding_a_mapping(self):
        self.config.write_text(json.dumps(self.mapping()))
        data = self.github_issue()
        fields = data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['fields']
        fields['nodes'].append(dict(fields['nodes'][0], id='other-field', name='STATUS'))
        fields['totalCount'] = 2
        self.fixture.write_text(json.dumps(data))
        patch = {'projectSync': {'boards': {'org/4': {'fields': {
            'Status': {'fieldId': 'field-4', 'start': 'id:active'}
        }}}}}
        args = ['org/repo', '--issue', '1', '--set', json.dumps(patch)]
        preview = self.run_command('config.sh', *args)
        self.run_command('config.sh', *args, '--confirm', preview['token'])
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual([u['fieldId'] for u in result['updates']], ['field-4'])
        effective = self.run_command('config.sh', 'org/repo')['effective']
        self.assertEqual(effective['projectSync']['boards']['org/4']['fields']['status']['complete'], 'done')

    def test_public_start_retry_after_partial_board_failure_reuses_workspace(self):
        self.setup_repository()
        mapping = json.loads(self.config.read_text())
        mapping['projectSync']['boards']['org/5'] = {'fields': {
            'Delivery stage': {'start': 'In progress', 'complete': 'Done'}
        }}
        self.config.write_text(json.dumps(mapping))
        self.env['FAIL_ITEM'] = 'item-5'
        self.run_command('start.sh', 'start', 'org/repo', '1', code=2, decode=False)
        del self.env['FAIL_ITEM']
        output = self.run_command('start.sh', 'resume', 'org/repo', '1', decode=False)
        self.assertIn('Status: existing_worktree', output)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(sum(call[:2] == ['issue', 'develop'] for call in calls), 1)
        edits = [call for call in calls if call[:2] == ['project', 'item-edit']]
        self.assertEqual([call[call.index('--id') + 1] for call in edits], ['item-4', 'item-5', 'item-5'])

    def test_config_lock_and_changed_discovery_preserve_saved_configuration(self):
        args = ['org/repo', '--issue', '1', '--set', json.dumps(self.mapping())]
        preview = self.run_command('config.sh', *args)
        before = self.config.read_bytes()
        lock = self.config.with_name('config.json.lock')
        lock.mkdir()
        self.run_command('config.sh', *args, '--confirm', preview['token'], code=2)
        self.assertEqual(self.config.read_bytes(), before)
        lock.rmdir()
        data = self.github_issue()
        data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['title'] = 'Renamed board'
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('config.sh', *args, '--confirm', preview['token'], code=2)
        self.assertEqual(result['status'], 'stale_preview')
        self.assertEqual(self.config.read_bytes(), before)

    def test_public_finish_missing_completion_mapping_preserves_open_issue(self):
        self.setup_repository()
        self.run_command('start.sh', 'start', 'org/repo', '1', decode=False)
        mapping = json.loads(self.config.read_text())
        mapping['projectSync']['boards']['org/4']['fields']['STATUS']['complete'] = 'Missing'
        self.config.write_text(json.dumps(mapping))
        before = self.calls.read_bytes()
        self.run_command('finish.sh', 'org/repo', '1', code=2, decode=False)
        self.assertEqual(self.calls.read_bytes(), before)
        self.assertEqual(json.loads(self.fixture.read_text())['data']['repository']['issue']['state'], 'OPEN')

    def test_public_finish_merged_pr_and_not_planned_closure(self):
        self.setup_repository()
        self.run_command('start.sh','start','org/repo','1',decode=False)
        self.env['FAKE_PRS'] = '[{"state":"MERGED","url":"https://example.invalid/pr","baseRefName":"main"}]'
        output = self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertIn('closed as completed because',output)
        self.assertEqual(json.loads(self.calls.read_text().splitlines()[-1])[-1],'done')
        data = json.loads(self.fixture.read_text())
        data['data']['repository']['issue']['stateReason'] = 'NOT_PLANNED'
        self.fixture.write_text(json.dumps(data))
        before = self.calls.read_bytes()
        self.run_command('finish.sh','org/repo','1',decode=False)
        self.assertEqual(self.calls.read_bytes(),before)

    def test_public_commands_do_not_require_a_python_runtime(self):
        self.setup_repository()
        sentinel = self.root / 'bin/python3'
        sentinel.write_text('#!/bin/sh\nprintf "unexpected Python runtime call" >&2\nexit 70\n')
        sentinel.chmod(0o755)
        self.run_command('config.sh', 'org/repo')
        self.run_command('start.sh', 'start', 'org/repo', '1', decode=False)
        self.run_command('status.sh', 'org/repo', '1', decode=False)
        self.run_command('finish.sh', 'org/repo', '1', decode=False)

    def test_reserved_javascript_names_are_configuration_data(self):
        mapping = self.mapping()
        mapping['customSetting'] = {'__proto__': {'retained': True}, 'constructor': ['keep']}
        data = self.github_issue()
        data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['fields']['nodes'][0]['name'] = '__proto__'
        mapping['projectSync']['boards']['org/4']['fields'] = {'__proto__': {'start': 'In progress', 'complete': 'Done'}}
        self.config.write_text(json.dumps(mapping))
        self.fixture.write_text(json.dumps(data))
        args = ['org/repo', '--issue', '1', '--set', '{"worktreeManager":"git"}']
        preview = self.run_command('config.sh', *args)
        self.run_command('config.sh', *args, '--confirm', preview['token'])
        self.assertEqual(json.loads(self.config.read_text())['customSetting'], mapping['customSetting'])
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual([u['fieldId'] for u in result['updates']], ['field-4'])

    def test_option_ids_remain_literal_process_arguments(self):
        self.config.write_text(json.dumps(self.mapping()))
        data = self.github_issue()
        option_id = 'active; touch SHOULD_NOT_EXIST'
        options = data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['fields']['nodes'][0]['options']
        next(option for option in options if option['id'] == 'active')['id'] = option_id
        self.fixture.write_text(json.dumps(data))
        self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual(json.loads(self.calls.read_text().splitlines()[-1])[-1], option_id)
        self.assertFalse((self.root / 'SHOULD_NOT_EXIST').exists())

    def test_unicode_case_variants_keep_matching_after_runtime_change(self):
        mapping = self.mapping()
        mapping['projectSync']['boards']['org/4']['fields'] = {'STRASSE': {'start': 'ΟΣ', 'complete': 'Done'}}
        data = self.github_issue()
        field = data['data']['repository']['issue']['projectItems']['nodes'][0]['project']['fields']['nodes'][0]
        field['name'] = 'Straße'
        next(option for option in field['options'] if option['id'] == 'active')['name'] = 'ος'
        self.config.write_text(json.dumps(mapping))
        self.fixture.write_text(json.dumps(data))
        result = self.run_command('project-transition.sh', 'start', 'org/repo', '1')
        self.assertEqual(result['updates'][0]['optionId'], 'active')



if __name__ == '__main__':
    unittest.main()
