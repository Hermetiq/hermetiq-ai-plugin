"""Contract and opt-in native lifecycle checks for the skills-only package."""
import hashlib
import json
import os
import select
import time
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'plugins/hermetiq/skills'

class PackageTests(unittest.TestCase):
    def test_native_catalog_preserves_cloud_plugin(self):
        market = json.loads((ROOT / '.agents/plugins/marketplace.json').read_text())
        entries = {entry['name']: entry for entry in market['plugins']}
        self.assertEqual(set(entries), {'hermetiq', 'hermetiq-self-hosted'})
        self.assertEqual((ROOT / entries['hermetiq']['source']['path']).resolve(), SKILLS.parent)
        self.assertEqual(entries['hermetiq']['policy'], {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'})

    def test_marketplace_points_at_canonical_skills(self):
        market = json.loads((ROOT / '.agents/plugins/marketplace.json').read_text())
        entry = next(e for e in market['plugins'] if e['name'] == 'hermetiq-self-hosted')
        self.assertEqual((ROOT / entry['source']['path']).resolve(), SKILLS)
        self.assertEqual(entry['policy'], {'installation': 'AVAILABLE', 'authentication': 'ON_USE'})

    def test_manifest_versions_and_no_bundled_connections(self):
        manifest = json.loads((SKILLS / '.codex-plugin/plugin.json').read_text())
        self.assertEqual(manifest['name'], 'hermetiq-self-hosted')
        self.assertEqual(manifest['skills'], ['./hermetiq', './on-prem-gke-install'])
        cloud = json.loads((ROOT / 'plugins/hermetiq/.claude-plugin/plugin.json').read_text())
        marketplace = json.loads((ROOT / '.claude-plugin/marketplace.json').read_text())
        self.assertEqual(manifest['version'], cloud['version'])
        self.assertTrue(all(p['version'] == manifest['version'] for p in marketplace['plugins']))
        forbidden = {'mcpServers', 'mcp', 'apps', 'hooks', 'onboardingSkill'}
        self.assertFalse(forbidden.intersection(manifest))
        for path in SKILLS.rglob('*'):
            self.assertNotIn(path.name, {'mcp.json', '.mcp.json', '.app.json', 'hooks.json'})
        self.assertEqual(sorted(p.parent.name for p in SKILLS.glob('*/SKILL.md')), ['hermetiq', 'on-prem-gke-install'])

    @unittest.skipUnless(os.environ.get('RUN_CODEX_PLUGIN_LIFECYCLE') == '1', 'opt-in installed Codex lifecycle')
    def test_native_install_update_remove_preserves_customer_connection(self):
        self.assertIsNotNone(shutil.which('codex'))
        with tempfile.TemporaryDirectory(prefix='hermetiq-codex-') as temp:
            temp = Path(temp)
            source = temp / 'marketplace'
            # This is an isolated lifecycle fixture, not another maintained skill tree.
            shutil.copytree(ROOT / '.agents', source / '.agents')
            shutil.copytree(SKILLS, source / 'plugins/hermetiq/skills')
            shutil.copytree(ROOT / 'plugins/hermetiq/.claude-plugin', source / 'plugins/hermetiq/.claude-plugin')
            home = temp / 'codex-home'
            home.mkdir()
            config = home / 'config.toml'
            customer = {'hermetiq': {'url': 'https://customer.invalid/mcp', 'enabled': True}}
            config.write_text('[mcp_servers.hermetiq]\nurl = "https://customer.invalid/mcp"\nenabled = true\n')
            env = {**os.environ, 'CODEX_HOME': str(home)}
            def run(*args):
                result = subprocess.run(['codex', '--no-daemon', 'plugin', *args], env=env, cwd=temp,
                                        text=True, capture_output=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertEqual(tomllib.loads(config.read_text())['mcp_servers'], customer)
                return json.loads(result.stdout)
            run('marketplace', 'add', str(source), '--json')
            available = run('list', '--available', '--marketplace', 'hermetiq', '--json')
            self.assertEqual({plugin['name'] for plugin in available['available']},
                             {'hermetiq', 'hermetiq-self-hosted'})
            installed = run('add', 'hermetiq-self-hosted@hermetiq', '--json')
            def verify(installed):
                cache = Path(installed['installedPath'])
                self.assertEqual(sorted(p.parent.name for p in cache.glob('*/SKILL.md')), ['hermetiq', 'on-prem-gke-install'])
                for original in SKILLS.rglob('*'):
                    if original.is_file() and original.name != 'plugin.json':
                        copied = cache / original.relative_to(SKILLS)
                        self.assertEqual(hashlib.sha256(original.read_bytes()).digest(), hashlib.sha256(copied.read_bytes()).digest())
                self.assertFalse(any(p.name in {'mcp.json','.mcp.json','.app.json','hooks.json'} for p in cache.rglob('*')))
            verify(installed)
            # Installation can succeed while an invalid skill path silently
            # loads zero skills. Check the running client's actual inventory.
            server = subprocess.Popen(['codex', 'app-server', '--stdio'], env=env,
                                      cwd=temp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True)
            try:
                def request(index, method, params):
                    server.stdin.write(json.dumps({'id': index, 'method': method, 'params': params}) + '\n')
                    server.stdin.flush()
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        if not select.select([server.stdout], [], [], 1)[0]:
                            continue
                        line = server.stdout.readline()
                        self.assertTrue(line, 'app-server exited before response')
                        message = json.loads(line)
                        if message.get('id') == index:
                            self.assertNotIn('error', message)
                            return message['result']
                    self.fail('app-server response timed out: ' + method)
                request(1, 'initialize', {'clientInfo': {'name': 'hermetiq-package-test', 'version': '1.0.0'},
                                          'capabilities': {'experimentalApi': True}})
                server.stdin.write(json.dumps({'method': 'initialized', 'params': {}}) + '\n')
                server.stdin.flush()
                inventory = request(2, 'skills/list', {'cwds': [str(temp)], 'forceReload': True})
                names = {skill['name'] for group in inventory['data'] for skill in group['skills']
                         if skill.get('pluginId') == 'hermetiq-self-hosted@hermetiq'}
                self.assertEqual(names, {'hermetiq-self-hosted:hermetiq', 'hermetiq-self-hosted:on-prem-gke-install'})
                details = request(3, 'plugin/read', {'marketplacePath': str(source / '.agents/plugins/marketplace.json'),
                                                     'pluginName': 'hermetiq-self-hosted'})['plugin']
                self.assertEqual({skill['name'] for skill in details['skills']}, names)
                for component in ('mcpServers', 'hooks', 'apps'):
                    self.assertEqual(details[component], [])
                cloud = request(4, 'plugin/read', {'marketplacePath': str(source / '.agents/plugins/marketplace.json'),
                                                   'pluginName': 'hermetiq'})['plugin']
                self.assertEqual(cloud['mcpServers'], ['hermetiq'])
                self.assertEqual({skill['name'] for skill in cloud['skills']},
                                 {'hermetiq:hermetiq', 'hermetiq:on-prem-gke-install'})
            finally:
                server.terminate()
                server.wait(timeout=10)
                server.stdin.close()
                server.stdout.close()
            self.assertEqual(tomllib.loads(config.read_text())['mcp_servers'], customer)
            path = source / 'plugins/hermetiq/skills/.codex-plugin/plugin.json'
            manifest = json.loads(path.read_text())
            manifest['version'] = '99.0.0'
            path.write_text(json.dumps(manifest))
            updated = run('add', 'hermetiq-self-hosted@hermetiq', '--json')
            self.assertEqual(updated['version'], '99.0.0')
            verify(updated)
            listing = run('list', '--marketplace', 'hermetiq', '--json')
            self.assertEqual(len(listing['installed']), 1)
            # Disabling the plugin changes only its own enabled flag.
            config.write_text(config.read_text().replace('[plugins."hermetiq-self-hosted@hermetiq"]\nenabled = true',
                                                         '[plugins."hermetiq-self-hosted@hermetiq"]\nenabled = false'))
            disabled = run('list', '--marketplace', 'hermetiq', '--json')
            self.assertFalse(disabled['installed'][0]['enabled'])
            run('remove', 'hermetiq-self-hosted@hermetiq', '--json')
            listing = run('list', '--marketplace', 'hermetiq', '--json')
            self.assertEqual(listing['installed'], [])
            self.assertFalse(Path(updated['installedPath']).exists())

if __name__ == '__main__':
    unittest.main()
