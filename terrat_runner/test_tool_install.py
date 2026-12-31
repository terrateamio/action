import hashlib
import os
import platform
import re
import subprocess
import tempfile
import unittest

LIB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'proxy',
    'lib')
ARCH = {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(platform.machine())


class ToolInstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.lib = os.path.join(self.tmp, 'lib')
        os.mkdir(self.lib)
        with open(os.path.join(LIB, 'install.sh')) as src:
            self.write('lib/install.sh', src.read())
        self.write('lib/checksums', '')
        self.write('lib/checksums-stategraph', '')
        self.release = self.write('tool.bin', 'the release')
        self.sha = hashlib.sha256(b'the release').hexdigest()

    def write(self, name, content):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as f:
            f.write(content)
        return path

    def bash(self, script):
        return subprocess.run(
            ['bash', '-euc', '. "$0/install.sh"; TOOL_ROOT="$0/../tools"\n' + script, self.lib],
            cwd=self.tmp,
            capture_output=True,
            text=True)

    def fetch(self):
        return self.bash(
            'fetch tool 1.0 "file://$PWD/tool.bin" "file://$PWD/sums" "$PWD/out"')

    def installed(self):
        return os.path.exists(os.path.join(self.tmp, 'out'))

    def test_checksum_of_the_repository(self):
        self.write('lib/checksums', 'tool 1.0 {} {}\n'.format(ARCH, self.sha))
        self.write('sums', '0' * 64 + '  tool.bin\n')
        res = self.fetch()
        self.assertEqual((0, ''), (res.returncode, res.stderr))
        self.assertTrue(self.installed())

    def test_wrong_checksum_of_the_repository(self):
        self.write('lib/checksums', 'tool 1.0 {} {}\n'.format(ARCH, '0' * 64))
        res = self.fetch()
        self.assertEqual(90, res.returncode)
        self.assertIn('ERROR: the checksum of', res.stderr)
        self.assertFalse(self.installed())

    def test_checksum_of_the_vendor(self):
        for sums in ['{}  tool.bin\n', '{} *tool.bin\n', '{}\n', 'f' * 64 + '  a\n{}  tool.bin\n']:
            with self.subTest(sums=sums):
                self.write('sums', sums.format(self.sha))
                res = self.fetch()
                self.assertEqual((0, ''), (res.returncode, res.stderr))

    def test_wrong_checksum_of_the_vendor(self):
        self.write('sums', '0' * 64 + '  tool.bin\n')
        self.assertEqual(90, self.fetch().returncode)
        self.assertFalse(self.installed())

    def test_no_checksum_installs_with_a_warning(self):
        for sums in [None, '', '<html></html>\n', 'f' * 64 + '  other.bin\n']:
            with self.subTest(sums=sums):
                if sums is not None:
                    self.write('sums', sums)
                res = self.fetch()
                self.assertEqual(0, res.returncode)
                self.assertIn('WARNING: no checksum found for tool 1.0', res.stderr)
                self.assertTrue(self.installed())

    def test_missing_release(self):
        os.remove(self.release)
        self.assertEqual(1, self.fetch().returncode)

    def test_install_runs_once_and_keeps_stdout_clean(self):
        res = self.bash('''
            f() { echo run | tee -a "$PWD/runs"; }
            install_tool "$(tool_dir tool 1.0)" f
            install_tool "$(tool_dir tool 1.0)" f''')
        self.assertEqual((0, ''), (res.returncode, res.stdout))
        with open(os.path.join(self.tmp, 'runs')) as f:
            self.assertEqual('run\n', f.read())

    def test_failed_install_uses_the_bundled_version(self):
        res = self.bash('''
            f() { echo run >> "$PWD/runs"; return 1; }
            for i in 1 2; do install_or_use bundled "$(tool_dir tool 2.0)" tool f; echo "$TOOL_BIN"; done
            wc -l < "$PWD/runs"''')
        self.assertEqual(['bundled', 'bundled', '1'], res.stdout.split())

    def test_wrong_checksum_does_not_use_the_bundled_version(self):
        res = self.bash('''
            f() { return 90; }
            install_or_use bundled "$(tool_dir tool 2.0)" tool f; echo "$TOOL_BIN"''')
        self.assertEqual((1, ''), (res.returncode, res.stdout))

    def test_directory_name_of_a_version_range(self):
        res = self.bash('tool_dir ansible "../2.16.*"')
        self.assertTrue(res.stdout.strip().endswith('/tools/ansible-.._2.16._'), res.stdout)


class ChecksumsTest(unittest.TestCase):
    def test_each_tool_has_one_version_and_both_architectures(self):
        with open(os.path.join(LIB, 'checksums')) as f:
            rows = [line.split() for line in f if not line.startswith('#')]
        tools = {}
        for tool, version, arch, sha in rows:
            self.assertRegex(sha, re.compile('^[0-9a-f]{64}$'))
            tools.setdefault(tool, []).append((version, arch))
        for tool, versions in tools.items():
            with self.subTest(tool=tool):
                self.assertEqual(1, len({v for v, _ in versions}))
                self.assertEqual(['amd64', 'arm64'], sorted(a for _, a in versions))


if __name__ == '__main__':
    unittest.main()
