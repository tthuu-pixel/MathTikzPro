import unittest
from unittest.mock import Mock, patch
from app_updates import RELEASES_URL, check_update


class UpdateTests(unittest.TestCase):
    def test_selects_newer_uploaded_installer_without_trusting_asset_url(self):
        def release(version, draft=False, state='uploaded'):
            return {'tag_name': f'v{version}', 'draft': draft, 'prerelease': True,
                    'assets': [{'name': f'MathTikzPro-Setup-{version}.exe', 'state': state,
                                'browser_download_url': 'https://example.invalid/file'}]}
        response = Mock(status_code=200)
        response.json.return_value = [release('0.5.0', draft=True), release('0.4.11', state='new'),
                                        release('0.4.9'), release('0.4.10')]
        with patch('app_updates.requests.get', return_value=response) as get:
            result = check_update('0.4.2', 'test-token')
        self.assertEqual(result, ('0.4.10', f'{RELEASES_URL}/download/v0.4.10/MathTikzPro-Setup-0.4.10.exe', True))
        self.assertFalse(get.call_args.kwargs['allow_redirects'])

    def test_private_repo_error_is_not_reported_as_up_to_date(self):
        with patch('app_updates.requests.get', return_value=Mock(status_code=404)):
            with self.assertRaises(ValueError):
                check_update('0.4.2', 'test-token')
