import io
import json
import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

User = get_user_model()


@pytest.mark.django_db
class TestAppearanceConfig:
    def test_public_branding_defaults(self, client):
        resp = client.get("/api/v1/branding/")
        assert resp.status_code == 200
        assert resp.json() == {
            "site_name": "周报空间",
            "wallpaper_mode": "forest",
            "custom_wallpaper_url": "",
        }

    def test_non_admin_cannot_access_appearance_config(self):
        member = User.objects.create_user("member_ui", account_status="active")
        c = Client()
        c.force_login(member)
        assert c.get("/api/v1/admin/config/appearance").status_code == 403
        assert c.patch(
            "/api/v1/admin/config/appearance",
            json.dumps({"version": 0, "values": {"site_name": "实验室"}}),
            content_type="application/json",
        ).status_code == 403

    def test_admin_can_update_site_name_wallpaper_and_reset(self, admin_client, client, local_files):
        initial = admin_client.get("/api/v1/admin/config/appearance")
        assert initial.status_code == 200
        data = initial.json()
        assert data["site_name"] == "周报空间"
        assert data["wallpaper_mode"] == "forest"

        # 修改系统名称和内置壁纸
        updated = admin_client.patch(
            "/api/v1/admin/config/appearance",
            json.dumps({"version": data["version"], "values": {"site_name": "AI 课题组周报", "wallpaper_mode": "workspace"}}),
            content_type="application/json",
        )
        assert updated.status_code == 200
        assert updated.json()["site_name"] == "AI 课题组周报"
        assert updated.json()["wallpaper_mode"] == "workspace"

        # 公开接口立即生效
        pub = client.get("/api/v1/branding/")
        assert pub.status_code == 200
        assert pub.json()["site_name"] == "AI 课题组周报"
        assert pub.json()["wallpaper_mode"] == "workspace"

        # 上传自定义壁纸（自动转为 WebP）
        buf = io.BytesIO()
        Image.new("RGB", (64, 36), (40, 120, 80)).save(buf, format="PNG")
        upload = SimpleUploadedFile("bg.png", buf.getvalue(), content_type="image/png")
        up_resp = admin_client.post("/api/v1/admin/config/appearance/wallpaper", {"file": upload})
        assert up_resp.status_code == 200
        up_data = up_resp.json()
        assert up_data["wallpaper_mode"] == "custom"
        assert up_data["has_custom_wallpaper"] is True
        assert up_data["custom_wallpaper_url"].startswith("/api/v1/branding/wallpaper?v=")

        # 公开壁纸接口返回 WebP
        img_resp = client.get(up_data["custom_wallpaper_url"])
        assert img_resp.status_code == 200
        assert img_resp["Content-Type"] == "image/webp"
        assert img_resp.content[:4] == b"RIFF" and img_resp.content[8:12] == b"WEBP"

        # 恢复默认
        reset = admin_client.patch(
            "/api/v1/admin/config/appearance",
            json.dumps({"version": up_data["version"], "reset": True}),
            content_type="application/json",
        )
        assert reset.status_code == 200
        assert reset.json()["site_name"] == "周报空间"
        assert reset.json()["wallpaper_mode"] == "forest"
