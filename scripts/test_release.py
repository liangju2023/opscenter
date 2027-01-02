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
