"""Execute only against the isolated staging database; never report record contents."""
import os
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client
from core.models import UserAccessProfile

assert os.environ.get("GIORGOS_DISABLE_PUSH") == "1"
assert "@giorgos-db:" in os.environ["DATABASE_URL"]
User = get_user_model()
with transaction.atomic():
    admin = User.objects.filter(is_active=True, is_superuser=True).first()
    assert admin is not None, "No existing administrator in restored data"
    client = Client(HTTP_HOST="localhost")
    client.force_login(admin)
    for path in ("/", "/meals/", "/glucose/", "/diapers/", "/analytics/", "/history/", "/feeding-performance/", "/documents/", "/reminders/"):
        response = client.get(path, secure=True)
        print(f"{path}: HTTP {response.status_code}")
        assert response.status_code == 200, path
    config = client.get("/push/config/", secure=True)
    assert config.status_code == 200 and config.json().get("enabled") is False
    print("Push configuration: disabled")
    profile = UserAccessProfile.objects.filter(role="doctor_readonly", user__is_active=True).first()
    assert profile is not None, "No restored read-only doctor"
    doctor = Client(HTTP_HOST="localhost")
    doctor.force_login(profile.user)
    response = doctor.get("/doctor-view/", secure=True)
    print(f"Read-only doctor view: HTTP {response.status_code}")
    assert response.status_code == 200
    transaction.set_rollback(True)
print("QA PASS; test database changes rolled back")
