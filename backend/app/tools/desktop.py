import sys

from app.integrations import desktop as _desktop

sys.modules[__name__] = _desktop
