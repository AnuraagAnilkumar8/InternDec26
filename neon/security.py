"""
Security helpers for OCSF Neon.

- LoginRequiredMiddleware: every page and API call needs a signed-in user. Pages redirect to
  the sign-in screen; JSON endpoints answer 401 instead of an HTML redirect.
- ContentSecurityPolicyMiddleware: tells the browser to run only this site's own scripts plus
  inline scripts that carry this request's random nonce, so injected markup can't run code.
- Sign-in throttling: too many wrong passwords from one address (or for one account) locks
  sign-in for a while, which makes password guessing impractical.
"""
import secrets

from django.conf import settings
from django.contrib.auth.middleware import LoginRequiredMiddleware as _LoginRequired
from django.core.cache import cache
from django.http import JsonResponse

JSON_PREFIXES = ('/api/', '/hud-api/')


class LoginRequiredMiddleware(_LoginRequired):
    def handle_no_permission(self, request, view_func):
        if request.path.startswith(JSON_PREFIXES):
            return JsonResponse({'ok': False, 'error': 'Sign in required.'}, status=401)
        return super().handle_no_permission(request, view_func)


class ContentSecurityPolicyMiddleware:
    """Content-Security-Policy with a fresh nonce per request (request.csp_nonce).

    'unsafe-eval' stays because Alpine.js evaluates its x-data/@click expressions; inline
    <script> blocks without the nonce, other sites' scripts, plugins and framing are all blocked.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        nonce = secrets.token_urlsafe(18)
        request.csp_nonce = nonce
        response = self.get_response(request)
        if 'Content-Security-Policy' not in response:
            response['Content-Security-Policy'] = '; '.join([
                "default-src 'self'",
                f"script-src 'self' 'nonce-{nonce}' 'unsafe-eval'",
                "style-src 'self' 'unsafe-inline'",
                "img-src 'self' data:",
                "font-src 'self'",
                "connect-src 'self'",
                "object-src 'none'",
                "base-uri 'self'",
                "form-action 'self'",
                "frame-ancestors 'none'",
            ])
        response.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
        return response


# -- sign-in throttling -------------------------------------------------------------------
def client_ip(request):
    return request.META.get('REMOTE_ADDR', '') or 'unknown'


def is_local(request):
    return client_ip(request) in ('127.0.0.1', '::1')


def _keys(request, username):
    keys = [f'neon-login-ip:{client_ip(request)}']
    if username:
        keys.append(f'neon-login-user:{username.strip().lower()[:150]}')
    return keys


def locked_out(request, username=''):
    limit = settings.LOGIN_MAX_FAILURES
    # An account tolerates a few more misses than one address, so one attacker can't lock you out quickly.
    return any(cache.get(k, 0) >= (limit if 'ip:' in k else limit * 2) for k in _keys(request, username))


def record_failure(request, username=''):
    for key in _keys(request, username):
        cache.add(key, 0, settings.LOGIN_LOCKOUT_SECONDS)
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)


def clear_failures(request, username=''):
    cache.delete_many(_keys(request, username))
