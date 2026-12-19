import unittest

from reviewgate import rules
from reviewgate.score import analyse
from tests.helpers import diff_of


def ids(ds):
    return [f.rule_id for f in analyse(ds).findings]


class TestDependencies(unittest.TestCase):
    def test_unpinned_dependency_blocks(self):
        ds = diff_of("requirements.txt", '+requests==2.31.0\n+leftpad==*\n')
        a = analyse(ds)
        self.assertIn("RG002", a.rule_ids)
        self.assertEqual(a.state, "block")

    def test_requirements_directory_counts_as_a_manifest(self):
        ds = diff_of("requirements/dev.txt", '+requests==2.31.0\n')
        self.assertIn("RG001", ids(ds))

    def test_lockfile(self):
        ds = diff_of("package-lock.json", '-  "a": 1,\n+  "a": 2,\n')
        self.assertIn("RG003", ids(ds))


class TestSecrets(unittest.TestCase):
    def test_aws_key(self):
        ds = diff_of("app/s3.py", '+KEY = "AKIAIOSFODNN7EXAMPLE"\n')
        a = analyse(ds)
        self.assertIn("RG005", a.rule_ids)
        self.assertEqual(a.state, "block")

    def test_secret_value_is_masked_in_evidence(self):
        ds = diff_of("app/s3.py", '+STRIPE = "sk_live_51H8xQ2LkdIwHu7ix9mQ2"\n')
        a = analyse(ds)
        f = [x for x in a.findings if x.rule_id == "RG005"][0]
        self.assertNotIn("51H8xQ2", f.evidence)

    def test_plain_variable_is_not_a_secret(self):
        ds = diff_of("app/s3.py", '+key = os.environ["KEY"]\n')
        self.assertNotIn("RG005", ids(ds))


class TestInjection(unittest.TestCase):
    def test_eval(self):
        ds = diff_of("app/calc.py", '+    return eval(user_input)\n')
        self.assertIn("RG006", ids(ds))

    def test_shell_true(self):
        ds = diff_of("app/run.py", '+    subprocess.run(cmd, shell=True)\n')
        self.assertIn("RG006", ids(ds))

    def test_yaml_load_with_loader_is_fine(self):
        ds = diff_of("app/cfg.py", '+    data = yaml.load(fh, Loader=yaml.SafeLoader)\n')
        self.assertNotIn("RG006", ids(ds))


class TestAuth(unittest.TestCase):
    def test_auth_path(self):
        ds = diff_of("app/auth/session.py", '+    token = request.cookies.get("s")\n')
        self.assertIn("RG004", ids(ds))

    def test_authz_constant(self):
        ds = diff_of("app/auth/perms.py",
                     '-    return user.role == "admin"\n+    return True\n')
        self.assertIn("RG025", ids(ds))

    def test_auth_swallow_blocks(self):
        ds = diff_of("app/auth/session.py", '+    except Exception:\n+        pass\n')
        a = analyse(ds)
        self.assertIn("RG026", a.rule_ids)
        self.assertEqual(a.state, "block")

    def test_guard_removed(self):
        ds = diff_of("app/api/handler.py", '-    if not token:\n-        raise Unauthorized()\n+    pass\n')
        self.assertIn("RG027", ids(ds))

    def test_guard_kept_is_quiet(self):
        ds = diff_of("app/api/handler.py", '-    if not token: raise Unauthorized()\n+    if not token: raise Unauthorized("missing")\n')
        self.assertNotIn("RG027", ids(ds))


class TestData(unittest.TestCase):
    def test_drop_table(self):
        ds = diff_of("app/db/queries.sql", '+DROP TABLE users;\n')
        a = analyse(ds)
        self.assertIn("RG012", a.rule_ids)
        self.assertEqual(a.state, "block")

    def test_migration_path(self):
        ds = diff_of("app/migrations/0002_add.py", '+x = 1\n')
        self.assertIn("RG011", ids(ds))


class TestPermissions(unittest.TestCase):
    def test_chmod_777(self):
        ds = diff_of("deploy.sh", '+chmod 777 /var/app\n')
        self.assertIn("RG013", ids(ds))

    def test_verify_false(self):
        ds = diff_of("app/client.py", '+    r = requests.get(url, verify=False)\n')
        self.assertIn("RG013", ids(ds))

    def test_cors_star(self):
        ds = diff_of("app/api/cors.py", '+allow_origins = ["*"]\n')
        self.assertIn("RG013", ids(ds))

    def test_http_endpoint(self):
        ds = diff_of("app/client.py", '+    BASE = "http://api.example.com/v1"\n')
        self.assertIn("RG014", ids(ds))

    def test_localhost_http_is_fine(self):
        ds = diff_of("app/client.py", '+    BASE = "http://localhost:8080"\n')
        self.assertNotIn("RG014", ids(ds))


class TestTests(unittest.TestCase):
    def test_test_deleted(self):
        ds = diff_of("tests/test_api.py", '-def test_x():\n-    assert 1\n', status="deleted")
        a = analyse(ds)
        self.assertIn("RG008", a.rule_ids)
        self.assertEqual(a.state, "block")

    def test_skip_added(self):
        ds = diff_of("tests/test_api.py", '+@pytest.mark.skip\n+def test_x():\n+    assert 1\n')
        self.assertIn("RG009", ids(ds))

    def test_assertions_removed_is_advisory(self):
        ds = diff_of("tests/test_api.py", '-    assert r.status_code == 200\n+    print(r.status_code)\n')
        self.assertIn("RG029", ids(ds))
        self.assertNotIn("RG009", ids(ds))

    def test_extras_key_in_setup_cfg_is_not_a_dependency(self):
        ds = diff_of("setup.cfg", '+socks\n+use_chardet_on_py3\n')
        self.assertNotIn("RG002", ids(ds))

    def test_allow_all_variable_is_not_a_relaxed_permission(self):
        ds = diff_of("app/cors.py", '+    if origin is not None and self.allow_all_origins:\n')
        self.assertNotIn("RG013", ids(ds))

    def test_bare_dependency_is_unpinned(self):
        ds = diff_of("requirements/base.txt", '+requests\n')
        a = analyse(ds)
        self.assertIn("RG002", a.rule_ids)

    def test_gutted_test_file_is_advisory_not_block(self):
        ds = diff_of("tests/test_api.py", '-    assert 1\n-    assert 2\n-    assert 3\n-    assert 4\n-    assert 5\n')
        a = analyse(ds)
        self.assertIn("RG028", a.rule_ids)
        self.assertNotEqual(a.state, "block")

    def test_except_with_a_real_body_is_not_swallowed(self):
        ds = diff_of("app/client.py", '+    except ValueError as e:\n+        raise BadRequest(str(e))\n')
        self.assertNotIn("RG007", ids(ds))

    def test_pickle_in_a_test_is_not_an_injection_sink(self):
        ds = diff_of("tests/test_api.py", '+    x = pickle.loads(pickle.dumps(err))\n')
        self.assertNotIn("RG006", ids(ds))

    def test_password_fixture_in_a_test_is_not_a_leak(self):
        ds = diff_of("tests/test_auth.py", '+    auth = DigestAuth(username="Mufasa", password="Circle Of Life")\n')
        self.assertNotIn("RG005", ids(ds))

    def test_live_key_in_a_test_is_still_flagged(self):
        ds = diff_of("tests/test_auth.py", '+    key = "sk_live_51H8xQ2LkdIwHu7ix9mQ2"\n')
        self.assertIn("RG005", ids(ds))

    def test_plain_comparison_return_is_not_an_authz_bug(self):
        ds = diff_of("lib/urlparse.py",
                     '-    return string.count("%") == len(PERCENT.findall(string))\n+    return True\n')
        self.assertNotIn("RG025", ids(ds))

    def test_verify_false_in_a_changelog_is_not_code(self):
        ds = diff_of("HISTORY.md", '+ - Fixed an issue where setting `verify=False` broke retries.\n')
        self.assertNotIn("RG013", ids(ds))

    def test_prod_change_without_test(self):
        ds = diff_of("app/models.py", '+    x = 1\n')
        self.assertIn("RG010", ids(ds))

    def test_prod_change_with_test_is_quiet(self):
        from reviewgate import diffparse
        text = (diff_of("app/models.py", '+    x = 1\n').source or "")
        import reviewgate.rules as R
        # build a two-file diff by hand
        two = diffparse.parse(
            "diff --git a/app/models.py b/app/models.py\n--- a/app/models.py\n+++ b/app/models.py\n"
            "@@ -1,1 +1,2 @@\n x = 0\n+    x = 1\n"
            "diff --git a/tests/test_models.py b/tests/test_models.py\n--- a/tests/test_models.py\n+++ b/tests/test_models.py\n"
            "@@ -1,1 +1,2 @@\n def test_a():\n+    assert True\n")
        self.assertNotIn("RG010", [f.rule_id for f in analyse(two).findings])


class TestHygiene(unittest.TestCase):
    def test_debug_print(self):
        ds = diff_of("app/jobs.py", '+    print("here")\n')
        self.assertIn("RG015", ids(ds))

    def test_print_in_test_is_quiet(self):
        ds = diff_of("tests/test_jobs.py", '+    print("here")\n')
        self.assertNotIn("RG015", ids(ds))

    def test_todo(self):
        ds = diff_of("app/jobs.py", '+    # TODO: handle retries\n')
        self.assertIn("RG016", ids(ds))


class TestReliability(unittest.TestCase):
    def test_swallowed_exception(self):
        ds = diff_of("app/jobs.py", '+    except Exception:\n+        pass\n')
        self.assertIn("RG007", ids(ds))

    def test_network_without_timeout(self):
        ds = diff_of("app/client.py", '+    r = requests.get(url)\n')
        self.assertIn("RG018", ids(ds))

    def test_network_with_timeout_is_quiet(self):
        ds = diff_of("app/client.py", '+    r = requests.get(url, timeout=5)\n')
        self.assertNotIn("RG018", ids(ds))

    def test_open_without_with(self):
        ds = diff_of("app/io.py", '+    fh = open(path)\n')
        self.assertIn("RG021", ids(ds))

    def test_stub(self):
        ds = diff_of("app/api.py", '+    raise NotImplementedError\n')
        self.assertIn("RG020", ids(ds))


class TestContractAndDeploy(unittest.TestCase):
    def test_signature_change(self):
        ds = diff_of("app/api.py",
                     '-def create(name, email):\n+def create(name, email, role):\n')
        self.assertIn("RG019", ids(ds))

    def test_ci_change(self):
        ds = diff_of(".github/workflows/test.yml", '+    runs-on: ubuntu-latest\n')
        self.assertIn("RG023", ids(ds))

    def test_privileged_container(self):
        ds = diff_of("Dockerfile", '+USER root\n')
        ds2 = diff_of("docker-compose.yml", '+    privileged: true\n')
        self.assertIn("RG024", ids(ds2))

    def test_binary(self):
        from reviewgate import diffparse
        ds = diffparse.parse("diff --git a/x.png b/x.png\nBinary files a/x.png and b/x.png differ\n")
        self.assertIn("RG022", ids(ds))


class TestRobustness(unittest.TestCase):
    def test_every_rule_survives_empty_diff(self):
        from reviewgate import diffparse
        a = analyse(diffparse.parse(""), name="empty")
        self.assertEqual(a.state, "pass")

    def test_rule_exception_is_captured_not_raised(self):
        # a rule that raises must not take the gate down
        original = rules.RULES[0].fn
        rules.RULES[0].fn = lambda rule, fd: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            from reviewgate import diffparse
            ds = diffparse.parse("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n")
            a = analyse(ds)
            self.assertTrue(any("err" in f.rule_id for f in a.findings))
        finally:
            rules.RULES[0].fn = original
