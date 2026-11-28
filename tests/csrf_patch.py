# يجعل requests.Session يرسل رمز CSRF مثل المتصفح: يقرأه من وسم meta قبل كل POST
import re, requests
_orig = requests.Session.post
def _post(self, url, data=None, **kw):
    base = url.split('/', 3); base = '/'.join(base[:3])
    if not kw.pop('no_csrf', False):
        t = re.search(r'name="csrf-token" content="([^"]+)"', self.get(base + "/login").text)
        data = dict(data or {}); data.setdefault("csrf_token", t.group(1) if t else "")
    return _orig(self, url, data=data, **kw)
requests.Session.post = _post
