import urllib.request, traceback

try:
    resp = urllib.request.urlopen('http://127.0.0.1:5000/')
    print('STATUS', resp.status)
    body = resp.read().decode('utf-8', errors='replace')
    print(body[:2000])
except Exception:
    traceback.print_exc()
