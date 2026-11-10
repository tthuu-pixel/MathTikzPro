"""Check the project's GitHub releases without storing credentials."""
import re

import requests


REPOSITORY = "tthuu-pixel/MathTikzPro"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases"


def check_update(current_version, token, cancelled=lambda: False):
    """Return (version, download URL, is preview) for the newest usable release."""
    current = tuple(map(int, current_version.split(".")))
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    newest = None
    page = 1
    while not cancelled():
        try:
            response = requests.get(
                API_URL, headers=headers, params={"per_page": 100, "page": page},
                timeout=(5, 15), allow_redirects=False,
            )
            if response.status_code in (401, 403, 404):
                raise ValueError("GitHub chưa cấp quyền đọc bản phát hành. Hãy kiểm tra token hoặc mở GitHub bằng trình duyệt.")
            if response.status_code != 200:
                raise ValueError(f"GitHub trả HTTP {response.status_code}. Hãy thử lại sau.")
            releases = response.json()
        except requests.RequestException:
            raise ValueError("Không đọc được bản phát hành từ GitHub. Hãy kiểm tra kết nối mạng.") from None
        if not isinstance(releases, list):
            raise ValueError("GitHub trả danh sách bản phát hành không hợp lệ.")
        for release in releases:
            if release.get("draft"):
                continue
            tag = release.get("tag_name", "")
            match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag)
            if not match:
                continue
            version = tuple(map(int, match.groups()))
            if version <= current or (newest and version <= newest[0]):
                continue
            label = ".".join(match.groups())
            filename = f"MathTikzPro-Setup-{label}.exe"
            if any(a.get("name") == filename and a.get("state") == "uploaded"
                   for a in release.get("assets", [])):
                url = f"{RELEASES_URL}/download/{tag}/{filename}"
                newest = (version, label, url, bool(release.get("prerelease")))
        if len(releases) < 100:
            break
        page += 1
    return newest[1:] if newest else None
