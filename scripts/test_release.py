"""Exercise failure handling without a Docker daemon."""
import unittest
from unittest.mock import Mock, call, patch

from scripts import release


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(slug="order", environment="test", image_id="new", previous_image="old",
                        git_sha="b", previous_sha="a", config_hash="approved", repository="https://git.test/team/app")
        self.project = Mock()
        self.project.running.return_value = ("old", True)
        self.project.config_hash.return_value = "approved"
        self.control = Mock(return_value=self.job)

        def metadata(ref):
            return dict(image_id=ref, repository=self.job["repository"], git_sha="a" if ref == "old" else "b")

        for mock in (patch.object(release, "Project", return_value=self.project),
                     patch.object(release, "metadata", side_effect=metadata),
                     patch.object(release, "control", self.control), patch("builtins.print")):
            mock.start()
            self.addCleanup(mock.stop)

    def test_deploy_respects_approved_config_and_previous_image(self):
        self.project.config_hash.return_value = "different"
        self.assertFalse(release.deploy(4))
        self.assertEqual(self.control.call_args.kwargs["outcome"], "failed")
        self.project.running.return_value = ("unknown", True)
        self.assertFalse(release.deploy(4))
        self.assertEqual(self.control.call_args.kwargs["outcome"], "blocked")
        self.project.switch.assert_not_called()

    def test_failure_restores_previous_image_even_if_progress_logging_fails(self):
        self.project.switch.side_effect = [release.Error("unhealthy"), None]
        self.control.side_effect = [self.job, {}, release.Error("unavailable"), {}]
        self.assertFalse(release.deploy(4))
        self.assertEqual(self.project.switch.call_args_list, [call("new", "approved"), call("old", "approved")])
        self.assertEqual(self.control.call_args.kwargs["outcome"], "failed")

    def test_failed_recovery_blocks_further_work(self):
        self.project.switch.side_effect = release.Error("unhealthy")
        self.assertFalse(release.deploy(4))
        self.assertEqual(self.control.call_args.kwargs["outcome"], "blocked")

    def test_failing_first_deploy_does_not_remove_foreign_container(self):
        self.job.update(previous_image=None, previous_sha=None)
        self.project.running.side_effect = [(None, False), ("foreign", False), ("foreign", False)]
        self.project.switch.side_effect = release.Error("unhealthy")
        self.assertFalse(release.deploy(4))
        self.project.compose.assert_not_called()
        self.assertEqual(self.control.call_args.kwargs["outcome"], "blocked")

    def test_reconcile_does_not_deploy_and_requires_healthy_container(self):
        self.project.running.return_value = ("new", False)
        with self.assertRaises(release.Error):
            release.deploy(4, reconcile=True)
        self.project.running.return_value = ("new", True)
        self.assertTrue(release.deploy(4, reconcile=True))
        self.project.switch.assert_not_called()
        self.assertEqual(self.control.call_args.kwargs["outcome"], "succeeded")


class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.proj = release.Project.__new__(release.Project)
        self.proj.context = "remote"
        self.proj.flags = ["--context", "remote"]
        self.repo = "https://git.example.org/demo/app"
        self.info = dict(repository=self.repo, git_sha="a", image_id="image")

    @patch("scripts.release.docker")
    def test_native_platform_required_before_remote_switch(self, docker):
        docker.side_effect = ["linux/aarch64", "linux/arm64", "linux/x86_64", "linux/arm64"]
        release.check_platform("new", self.proj.flags, local=True)
        with self.assertRaisesRegex(release.Error, "架构"):
            release.check_platform("new", self.proj.flags, local=False)

    @patch("scripts.release.docker")
    def test_requires_ssh_and_pins_endpoint_and_daemon(self, docker):
        for host in ("unix:///var/run/docker.sock", "tcp://server:2375", "ssh://u:p@server"):
            docker.return_value = host
            with self.assertRaises(release.Error):
                self.proj.destination()
        docker.side_effect = ["ssh://server", "id1", "ssh://server", "id2"]
        self.assertNotEqual(self.proj.destination(), self.proj.destination())

    @patch("scripts.release.transfer_image")
    @patch("scripts.release.metadata")
    @patch("scripts.release.check_platform")
    def test_transfer_only_if_missing_then_verify(self, check, metadata, transfer):
        metadata.side_effect = [release.Error("missing"), self.info, self.info]
        self.proj.prepare_image("image", "a", self.repo, True)
        check.assert_called_once_with("image", self.proj.flags, local=True)
        transfer.assert_called_once_with("image", self.proj.flags)
        self.assertEqual(metadata.call_args_list, [
            call("image", self.proj.flags), call("image"), call("image", self.proj.flags)])
        metadata.side_effect = [self.info]
        self.proj.prepare_image("image", "a", self.repo, True)
        self.assertEqual(transfer.call_count, 1)

    @patch("scripts.release.transfer_image")
    @patch("scripts.release.metadata")
    def test_mismatch_or_missing_previous_image_prevents_transfer(self, metadata, transfer):
        metadata.side_effect = [release.Error("missing"), self.info]
        with self.assertRaises(release.Error):
            self.proj.prepare_image("image", "other", self.repo, True)
        metadata.side_effect = release.Error("missing")
        with self.assertRaises(release.Error):
            self.proj.prepare_image("image", "a", self.repo, False)
        transfer.assert_not_called()


class GitTests(unittest.TestCase):
    def test_fetch_locks_commit_without_changing_the_worktree(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as root:
            upstream, checkout = Path(root) / "upstream", Path(root) / "checkout"
            release.git(root, "init", "-b", "main", str(upstream))

            def commit(text):
                (upstream / "version").write_text(text)
                release.git(upstream, "add", "version")
                release.git(upstream, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "commit", "-m", text)
                return release.git(upstream, "rev-parse", "HEAD")

            first = commit("first")
            release.git(root, "clone", "--local", str(upstream), str(checkout))
            second = commit("second")
            (checkout / "version").write_text("uncommitted")
            source = dict(directory=checkout, branch="main", local_only=False,
                          repository="https://example.com/org/app", slug="sample")
            # The temporary upstream is a local directory. Exercise the real fetch and ref resolution.
            with patch.object(release, "origin", return_value=source["repository"]):
                self.assertEqual(release.revision(source), second)
                self.assertEqual(release.revision({**source, "local_only": True}), first)
            self.assertEqual((checkout / "version").read_text(), "uncommitted")
            with self.assertRaises(release.Error):
                release.revision(source)
