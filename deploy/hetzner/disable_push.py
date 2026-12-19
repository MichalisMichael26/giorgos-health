"""Image-local patch: disable browser push without altering reminder/history records."""
from pathlib import Path

def replace_once(path, old, new):
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise RuntimeError(f"Unexpected source format: {path}")
    p.write_text(text.replace(old, new, 1), encoding="utf-8")

views = "core/push_views.py"
replace_once(views, "import json\n", "import json\nimport os\n")
for name in ("push_subscribe", "push_unsubscribe", "push_test"):
    needle = f"def {name}(request):\n"
    replace_once(views, needle, needle + '    if os.environ.get("GIORGOS_DISABLE_PUSH") == "1":\n        return JsonResponse({"ok": False, "error": "push_disabled"}, status=403)\n')
replace_once(views, "def push_public_config(request):\n", 'def push_public_config(request):\n    if os.environ.get("GIORGOS_DISABLE_PUSH") == "1":\n        return JsonResponse({"enabled": False, "publicKey": ""})\n')
utils = "core/push_utils.py"
replace_once(utils, "def _send_to_subscription(subscription, payload):\n", 'def _send_to_subscription(subscription, payload):\n    if os.environ.get("GIORGOS_DISABLE_PUSH") == "1":\n        return False, None, "push_disabled"\n')
replace_once(utils, "    if not _try_dispatch_lock():\n", '    if os.environ.get("GIORGOS_DISABLE_PUSH") == "1":\n        return counters\n\n    if not _try_dispatch_lock():\n')
